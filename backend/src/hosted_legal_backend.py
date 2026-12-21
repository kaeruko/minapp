from __future__ import annotations

import hashlib
import json
import secrets
import time
import uuid
from typing import Any

from aws_backend import _User, _aws_error_code, _item_string, _string_attr
from errors import ApiProblem
from hosted_builtin_registry import merged_builtin_templates
from hosted_catalog_backend import (
    BUILTIN_TEMPLATES,
    HOSTED_CONTENT_SESSION_SECONDS,
    HOSTED_CONTENT_TTL_GRACE_SECONDS,
    HostedCatalogBackend,
    _files_json,
    _item_files,
    _optional_number,
    _optional_string,
)
from hosted_legal import validate_legal_versions
from hosted_platform_backend import (
    RUNTIME_SESSION_TTL_SECONDS,
    _new_recovery_code,
    _now_iso,
    _number_attr,
    _recovery_hash,
)

class HostedLegalBackend(HostedCatalogBackend):
    """Hosted catalog backend with auditable registration consent records."""

    @staticmethod
    def _hosted_builtin_templates() -> dict[str, dict[str, Any]]:
        return merged_builtin_templates(BUILTIN_TEMPLATES)

    def list_builtin_templates(self) -> list[dict[str, Any]]:
        templates = self._hosted_builtin_templates()
        private_fields = {
            "source_key",
            "accepts",
            "edits",
            "thumbnail_path",
            "thumbnail_content_type",
        }
        return [
            {
                field: value
                for field, value in templates[builtin_id].items()
                if field not in private_fields
            }
            for builtin_id in sorted(templates)
        ]

    def install_builtin(
        self,
        auth_subject: str,
        group_id: str,
        builtin_id: str,
    ) -> dict[str, Any]:
        creator = self._user_by_auth_subject(auth_subject)
        self._require_active_membership(creator.user_id, group_id)
        template = self._hosted_builtin_templates().get(builtin_id)
        if template is None:
            raise ApiProblem(404, "builtin_not_found", "指定されたビルトインアプリはありません。")
        self._require_app_capacity(group_id)

        for item in self._group_app_items(group_id):
            if (
                item.get("builtin_id", {}).get("S") == builtin_id
                and item.get("source_kind", {}).get("S") == "builtin"
            ):
                raise ApiProblem(
                    409,
                    "builtin_already_installed",
                    "このビルトインアプリはすでに入っています。",
                )

        app_id = uuid.uuid4().hex
        created_at = _now_iso()
        thumbnail = self._template_thumbnail(template)
        common = {
            "entity": _string_attr("app"),
            "app_id": _string_attr(app_id),
            "group_id": _string_attr(group_id),
            "title": _string_attr(str(template["title"])),
            "owner_user_id": _string_attr(creator.user_id),
            "source_kind": _string_attr("builtin"),
            "builtin_id": _string_attr(builtin_id),
            "builtin_version": _number_attr(int(template["version"])),
            "builtin_asset_path": _string_attr(str(template["asset_path"])),
            "editable": {"BOOL": False},
            "created_at": _string_attr(created_at),
        }
        for contract_field in ("accepts", "edits"):
            formats = template.get(contract_field)
            if formats is not None:
                common[f"{contract_field}_json"] = _string_attr(
                    json.dumps(formats, separators=(",", ":"))
                )
        app_meta = {
            "pk": _string_attr(f"APP#{app_id}"),
            "sk": _string_attr("META"),
            **common,
        }
        if thumbnail is not None:
            thumbnail_bytes, thumbnail_content_type = thumbnail
            app_meta["thumbnail_bytes"] = {"B": thumbnail_bytes}
            app_meta["thumbnail_content_type"] = _string_attr(
                thumbnail_content_type
            )
            app_meta["thumbnail_updated_at"] = _string_attr(created_at)
        group_index = {
            "pk": _string_attr(f"GROUP#{group_id}"),
            "sk": _string_attr(f"APP#{app_id}"),
            **common,
        }
        self._transact_put_new([app_meta, group_index])
        return self._public_hosted_app(app_meta)

    def _read_parent_source(
        self, parent: dict[str, Any]
    ) -> tuple[bytes, list[str], str]:
        if _item_string(parent, "source_kind") != "builtin":
            return super()._read_parent_source(parent)

        builtin_id = _item_string(parent, "builtin_id")
        template = self._hosted_builtin_templates().get(builtin_id)
        if (
            template is None
            or _optional_number(parent, "builtin_version") != template["version"]
        ):
            raise RuntimeError(
                "Installed built-in references an unsupported template version"
            )
        return self._read_zip_object(
            bucket=self._upload_bucket,
            key=str(template["source_key"]),
        )

    def register(
        self,
        login_id: str,
        password: str,
        terms_version: str,
        privacy_version: str,
        *,
        anonymous_subject: str | None = None,
    ) -> dict[str, Any]:
        validate_legal_versions(terms_version, privacy_version)

        anonymous = None
        if anonymous_subject is not None:
            anonymous = self._user_by_auth_subject(anonymous_subject)
            if not anonymous.is_anonymous:
                raise ApiProblem(409, "already_registered", "このアカウントは登録済みです。")
        user_id = anonymous.user_id if anonymous is not None else uuid.uuid4().hex
        recovery_code = _new_recovery_code()
        recovery_hash = _recovery_hash(recovery_code)
        accepted_at = _now_iso()
        identity_write_started = False

        try:
            self._cognito.admin_create_user(
                UserPoolId=self._user_pool_id,
                Username=login_id,
                TemporaryPassword=password,
                MessageAction="SUPPRESS",
            )
        except Exception as exc:
            code = _aws_error_code(exc)
            if code == "UsernameExistsException":
                raise ApiProblem(409, "login_id_conflict", "このIDはすでに使われています。") from exc
            if code == "InvalidPasswordException":
                raise ApiProblem(400, "invalid_password", "パスワードがポリシーを満たしていません。") from exc
            raise

        try:
            self._cognito.admin_set_user_password(
                UserPoolId=self._user_pool_id,
                Username=login_id,
                Password=password,
                Permanent=True,
            )
            auth_subject = self._cognito_subject(login_id)
            user = _User(
                user_id=user_id,
                auth_subject=auth_subject,
                login_id=login_id,
                role="user",
                status="active",
            )
            auth_item = self._auth_item(user)
            user_item = self._user_item(user)
            registration_fields = {
                "recovery_hash": _string_attr(recovery_hash),
                "terms_version": _string_attr(terms_version),
                "privacy_version": _string_attr(privacy_version),
                "terms_accepted": {"BOOL": True},
                "privacy_accepted": {"BOOL": True},
                "terms_accepted_at": _string_attr(accepted_at),
                "privacy_accepted_at": _string_attr(accepted_at),
            }
            for item in (auth_item, user_item):
                item.update(registration_fields)
            identity_write_started = True
            if anonymous is None:
                self._transact_put_new([auth_item, user_item])
            else:
                self._convert_anonymous_identity(anonymous, user, auth_item, registration_fields)
        except Exception as original_exc:
            # A timeout can occur after DynamoDB commits the handoff. Never
            # delete the new Cognito identity when its commit status is unknown.
            if (anonymous is not None and identity_write_started
                    and _aws_error_code(original_exc) != "TransactionCanceledException"):
                raise
            try:
                self._cognito.admin_delete_user(
                    UserPoolId=self._user_pool_id,
                    Username=login_id,
                )
            except Exception as cleanup_exc:
                raise RuntimeError(
                    "Hosted registration failed after Cognito user creation, and cleanup also failed."
                ) from cleanup_exc
            if anonymous is not None and _aws_error_code(original_exc) == "TransactionCanceledException":
                raise ApiProblem(409, "registration_conflict", "登録状態が更新されました。登録したIDでログインをお試しください。") from original_exc
            raise original_exc

        return {
            "user_id": user.user_id,
            "login_id": user.login_id,
            "role": user.role,
            "status": user.status,
            "recovery_code": recovery_code,
            "legal": {
                "terms_version": terms_version,
                "privacy_version": privacy_version,
                "accepted_at": accepted_at,
            },
        }

    def _convert_anonymous_identity(
        self, anonymous: _User, user: _User, auth_item: dict[str, Any], fields: dict[str, Any],
    ) -> None:
        values = {f":{name}": value for name, value in fields.items()}
        values.update({
            ":old_subject": _string_attr(anonymous.auth_subject),
            ":new_subject": _string_attr(user.auth_subject),
            ":active": _string_attr("active"),
            ":anonymous": {"BOOL": True},
            ":registered": {"BOOL": False},
            ":login": _string_attr(user.login_id),
        })
        assignments = ", ".join(f"{name} = :{name}" for name in fields)
        user_pk = f"USER#{user.user_id}"
        group_pk = f"GROUP#{user.user_id}"
        workspace_memberships = [
            {"Update": {
                "TableName": self._table_name,
                "Key": {"pk": _string_attr(pk), "sk": _string_attr(sk)},
                "ConditionExpression": "attribute_exists(pk)",
                "UpdateExpression": "SET login_id = :login",
                "ExpressionAttributeValues": {":login": values[":login"]},
            }}
            for pk, sk in ((user_pk, group_pk), (group_pk, f"MEMBER#{user.user_id}"))
        ]
        self._dynamodb.transact_write_items(TransactItems=[
            {"Put": {
                "TableName": self._table_name, "Item": auth_item,
                "ConditionExpression": "attribute_not_exists(pk)",
            }},
            {"Update": {
                "TableName": self._table_name,
                "Key": {"pk": _string_attr(user_pk), "sk": _string_attr("PROFILE")},
                "ConditionExpression": "auth_subject = :old_subject AND is_anonymous = :anonymous AND #status = :active",
                "UpdateExpression": (
                    "SET auth_subject = :new_subject, login_id = :login, "
                    f"is_anonymous = :registered, {assignments}"
                ),
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": values,
            }},
            {"Update": {
                "TableName": self._table_name,
                "Key": {"pk": _string_attr(f"AUTH#{anonymous.auth_subject}"), "sk": _string_attr("PROFILE")},
                "ConditionExpression": "#status = :active AND is_anonymous = :anonymous",
                "UpdateExpression": "SET #status = :converted",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": {
                    ":active": values[":active"], ":anonymous": values[":anonymous"],
                    ":converted": _string_attr("converted"),
                },
            }},
            *workspace_memberships,
        ])

    def create_launch_session(
        self,
        auth_subject: str,
        group_id: str,
        app_id: str,
    ) -> dict[str, Any]:
        """Atomically mint content and Runtime capabilities for one Hosted app launch."""

        user = self._user_by_auth_subject(auth_subject)
        self._require_active_membership(user.user_id, group_id)
        app = self._require_app_in_group(app_id, group_id)
        self._require_not_deleting(app)

        published_version = _optional_number(app, "published_version")
        published_key = _optional_string(app, "published_key")
        published_sha256 = _optional_string(app, "published_sha256")
        if published_version is None or published_key is None or published_sha256 is None:
            raise ApiProblem(409, "app_unpublished", "This app has no published version.")
        files = _item_files(app, "published_files_json")

        content_token = secrets.token_urlsafe(32)
        runtime_token = secrets.token_urlsafe(32)
        content_token_hash = hashlib.sha256(content_token.encode("ascii")).hexdigest()
        runtime_token_hash = hashlib.sha256(runtime_token.encode("ascii")).hexdigest()
        now_epoch = int(time.time())
        content_expires_at = now_epoch + HOSTED_CONTENT_SESSION_SECONDS
        runtime_expires_at = now_epoch + RUNTIME_SESSION_TTL_SECONDS

        content_session = {
            "pk": _string_attr(f"HOSTEDCONTENT#{content_token_hash}"),
            "sk": _string_attr("META"),
            "entity": _string_attr("hosted_content_session"),
            "user_id": _string_attr(user.user_id),
            "group_id": _string_attr(group_id),
            "app_id": _string_attr(app_id),
            "published_version": _number_attr(published_version),
            "published_key": _string_attr(published_key),
            "published_sha256": _string_attr(published_sha256),
            "published_files_json": _string_attr(_files_json(files)),
            "expires_at_epoch": _number_attr(content_expires_at),
            "ttl_epoch": _number_attr(
                content_expires_at + HOSTED_CONTENT_TTL_GRACE_SECONDS
            ),
        }
        runtime_session = {
            "pk": _string_attr(f"RUNTIMESESSION#{runtime_token_hash}"),
            "sk": _string_attr("META"),
            "entity": _string_attr("runtime_session"),
            "group_id": _string_attr(group_id),
            "app_id": _string_attr(app_id),
            "user_id": _string_attr(user.user_id),
            "expires_at_epoch": _number_attr(runtime_expires_at),
            "ttl_epoch": _number_attr(runtime_expires_at + 24 * 60 * 60),
        }

        # Both capability rows live in the metadata table, so a single DynamoDB
        # transaction gives all-or-nothing launch creation. There is no partial
        # session to clean up if the write fails.
        self._transact_put_new([content_session, runtime_session])

        return {
            "content_path": f"/hosted/content/{content_token}/index.html",
            "content_expires_in": HOSTED_CONTENT_SESSION_SECONDS,
            "runtime_token": runtime_token,
            "runtime_expires_in": RUNTIME_SESSION_TTL_SECONDS,
            "published_version": published_version,
        }
