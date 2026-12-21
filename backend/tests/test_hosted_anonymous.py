from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import abuse_entry
from aws_backend import _string_attr
from errors import ApiProblem
from hosted_anonymous import start_anonymous_session
from hosted_backend import HOSTED_COMMUNITY_GROUP_ID
from hosted_legal import PRIVACY_VERSION, TERMS_VERSION
from hosted_shop_preview_state_backend import HostedShopPreviewStateBackend
from test_hosted_backend import FakeAwsError, FakeCognito
from test_hosted_catalog_backend import FakeS3, QuotaFakeDynamoDb, source_zip


class GuestCognito(FakeCognito):
    def initiate_auth(self, **request):
        params = request["AuthParameters"]
        user = self.users.get(params["USERNAME"])
        if user and user["temporary"] and params["PASSWORD"] == user["password"]:
            return {"ChallengeName": "NEW_PASSWORD_REQUIRED", "Session": user["sub"]}
        return super().initiate_auth(**request)

    def respond_to_auth_challenge(self, **request):
        params = request["ChallengeResponses"]
        login = params["USERNAME"]
        user = self.users[login]
        if not user["temporary"] or request["Session"] != user["sub"]:
            raise FakeAwsError("NotAuthorizedException")
        self.admin_set_user_password(
            UserPoolId="pool", Username=login, Password=params["NEW_PASSWORD"], Permanent=True,
        )
        return self.initiate_auth(
            ClientId="client", AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": login, "PASSWORD": params["NEW_PASSWORD"]},
        )


class HostedAnonymousTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cognito = GuestCognito()
        self.metadata = QuotaFakeDynamoDb()
        self.runtime = QuotaFakeDynamoDb()
        self.s3 = FakeS3()
        self.backend = HostedShopPreviewStateBackend(
            cognito=self.cognito, dynamodb=self.metadata, runtime_dynamodb=self.runtime,
            s3=self.s3, user_pool_id="pool", app_client_id="client", table_name="metadata",
            runtime_table_name="runtime", upload_bucket="uploads", published_bucket="published",
        )
        self.installation = "a" * 32
        self.secret = "b" * 64

    def _start(self) -> str:
        session = start_anonymous_session(self.backend, self.installation, self.secret)
        self.assertTrue(session["refresh_token"])
        return self.cognito.users[f"guest_{self.installation}"]["sub"]

    def _official_shop_app(self) -> str:
        app_id = "c" * 32
        key = "original.zip"
        data = source_zip("<p>original</p>")
        self.s3.objects[("published", key)] = data
        self.metadata.items[(f"APP#{app_id}", "META")] = {
            "title": _string_attr("ショップ作品"),
            "shop_visibility": _string_attr("listed"),
            "published_key": _string_attr(key),
            "published_version": {"N": "1"},
            "published_at": _string_attr("2026-12-21T00:00:00Z"),
            "published_sha256": _string_attr(hashlib.sha256(data).hexdigest()),
            "published_files_json": _string_attr('["index.html"]'),
        }
        return app_id

    def test_retry_and_resume_keep_the_same_identity_and_workspace(self) -> None:
        subject = self._start()
        user = self.backend._user_by_auth_subject(subject)
        self.assertTrue(user.is_anonymous)
        self.assertTrue(all("personal_workspace" not in group for group in self.backend.list_groups(subject)))
        personal = [
            group for group in self.backend.list_groups_with_personal_workspace(subject)
            if group.get("personal_workspace")
        ]
        self.assertEqual([group["group_id"] for group in personal], [user.user_id])
        self.assertEqual(self._start(), subject)
        start_anonymous_session(self.backend, self.installation, self.secret, resume_only=True)
        self.assertEqual(self.cognito.counter, 1)
        self.assertEqual(len(self.metadata.items), 5)

        with self.assertRaises(ApiProblem) as wrong_secret:
            start_anonymous_session(self.backend, self.installation, "d" * 64)
        self.assertEqual(wrong_secret.exception.status_code, 401)
        with self.assertRaises(ApiProblem):
            start_anonymous_session(self.backend, "e" * 32, self.secret, resume_only=True)
        self.assertEqual(self.cognito.counter, 1)

    def test_registration_preserves_shop_copy_edits_and_private_runtime_data(self) -> None:
        subject = self._start()
        user_id = self.backend.me(subject)["user"]["user_id"]
        shop_id = self._official_shop_app()
        with self.assertRaises(ApiProblem) as denied:
            self.backend.add_shop_app_to_group(subject, shop_id, "1", HOSTED_COMMUNITY_GROUP_ID)
        self.assertEqual(denied.exception.error, "registration_required")

        copy = self.backend.add_shop_app_to_group(subject, shop_id, "1", user_id)
        app_id = copy["app_id"]
        edited = source_zip("<p>my custom copy</p>")
        self.backend.update_editable_source(subject, user_id, app_id, 1, edited)
        self.assertEqual(self.backend.publish_app(subject, user_id, app_id, 2)["published_version"], 1)
        launch = self.backend.create_launch_session(subject, user_id, app_id)
        self.backend.set_runtime_user_state(launch["runtime_token"], "save", {"level": 3})
        with self.assertRaises(ApiProblem) as denied:
            self.backend.set_shop_visibility(subject, app_id, "listed")
        self.assertEqual(denied.exception.error, "registration_required")

        other = self.backend.register("existing", "secret12", TERMS_VERSION, PRIVACY_VERSION)
        with self.assertRaises(ApiProblem) as duplicate:
            self.backend.register(
                "existing", "otherpass", TERMS_VERSION, PRIVACY_VERSION, anonymous_subject=subject,
            )
        self.assertEqual(duplicate.exception.error, "login_id_conflict")
        self.assertEqual(self.cognito.users["existing"]["password"], "secret12")
        self.assertNotEqual(other["user_id"], user_id)
        with self.assertRaises(ApiProblem) as private:
            self.backend.create_launch_session(self.cognito.users["existing"]["sub"], user_id, app_id)
        self.assertEqual(private.exception.status_code, 403)
        self.assertEqual(self.backend.me(subject)["user"]["user_id"], user_id)

        result = self.backend.register(
            "new-owner", "secret12", TERMS_VERSION, PRIVACY_VERSION, anonymous_subject=subject,
        )
        new_subject = self.cognito.users["new-owner"]["sub"]
        self.assertEqual(result["user_id"], user_id)
        self.assertNotEqual(subject, new_subject)
        self.assertFalse(self.backend._user_by_auth_subject(new_subject).is_anonymous)
        self.assertEqual(self.backend.add_shop_app_to_group(new_subject, shop_id, "1", user_id)["app_id"], app_id)
        _, source = self.backend.get_editable_source(new_subject, user_id, app_id)
        self.assertEqual(source["revision"], 2)
        token = self.backend.create_launch_session(new_subject, user_id, app_id)["runtime_token"]
        self.assertEqual(self.backend.get_runtime_user_state(token, "save")["value"], {"level": 3})
        with self.assertRaises(ApiProblem) as revoked:
            self.backend.me(subject)
        self.assertEqual(revoked.exception.error, "account_inactive")
        with self.assertRaises(ApiProblem) as converted:
            start_anonymous_session(self.backend, self.installation, self.secret, resume_only=True)
        self.assertEqual(converted.exception.error, "anonymous_account_converted")
        self.assertEqual(self.backend.set_shop_visibility(new_subject, app_id, "listed")["shop_visibility"], "listed")

    def test_provisioning_routes_require_girls_and_apply_rate_limits(self) -> None:
        event = {
            "rawPath": "/hosted/account/anonymous",
            "requestContext": {"http": {"method": "POST", "sourceIp": "192.0.2.1"}},
            "headers": {"content-type": "application/json"},
            "body": json.dumps({
                "installation_id": self.installation, "secret": self.secret, "resume_only": False,
            }),
        }
        with patch.object(abuse_entry, "HOSTED_EDITION_ID", "kobo"):
            self.assertEqual(abuse_entry.hosted_lambda_handler(event, None)["statusCode"], 404)
        with (patch.object(abuse_entry, "get_abuse_guard") as limiter,
              patch.object(abuse_entry.hosted_shop_handler, "_shared_backend", return_value=self.backend)):
            limiter.return_value.check.side_effect = ApiProblem(429, "rate_limited", "limited")
            self.assertEqual(abuse_entry.hosted_lambda_handler(event, None)["statusCode"], 429)
            self.assertEqual(self.cognito.counter, 0)
            event["rawPath"] = "/hosted/account/register"
            self.assertEqual(abuse_entry.hosted_lambda_handler(event, None)["statusCode"], 401)
