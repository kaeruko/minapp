from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

BACKEND_SRC = Path(__file__).resolve().parents[1] / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

import hosted_handler  # noqa: E402
import hosted_shop_handler  # noqa: E402
from hosted_girls_shop_backend import HostedGirlsShopBackend  # noqa: E402
from hosted_user_state_backend import HostedUserStateBackend  # noqa: E402

APP_ID = "a" * 32
GROUP_ID = "b" * 32
USER_ID = "c" * 32


class FakeBackend(HostedGirlsShopBackend):
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def list_shop_apps(self) -> list[dict[str, Any]]:
        self.calls.append(("list",))
        return [
            {
                "app_id": APP_ID,
                "version": "3",
                "title": "放課後ねこ",
                "owner_user_id": USER_ID,
                "owner_display_name": "creator",
                "published_at": "2026-09-13T02:00:00Z",
                "sha256": "d" * 64,
                "thumbnail_path": f"/shop/apps/{APP_ID}/thumbnail",
            }
        ]

    def get_shop_preview_file(
        self, app_id: str, version: str, path: str
    ) -> tuple[bytes, str]:
        self.calls.append(("preview", app_id, version, path))
        return b"<h1>published preview</h1>", "text/html; charset=utf-8"

    def set_shop_visibility(
        self, auth_subject: str, app_id: str, visibility: str
    ) -> dict[str, Any]:
        self.calls.append(("visibility", auth_subject, app_id, visibility))
        return {"app_id": app_id, "shop_visibility": visibility}

    def create_shop_launch(
        self, auth_subject: str, app_id: str, version: str
    ) -> dict[str, Any]:
        self.calls.append(("launch", auth_subject, app_id, version))
        return {
            "content_path": "/shop/content/token-value-abcdefghijklmnopqrstuvwxyz/index.html",
            "runtime_token": "runtime-token-value-abcdefghijklmnopqrstuvwxyz",
            "expires_in": 600,
        }

    def create_shop_download(
        self, auth_subject: str, app_id: str, version: str
    ) -> dict[str, Any]:
        self.calls.append(("download", auth_subject, app_id, version))
        return {
            "url": "https://download.example.com/source.zip?sig=x",
            "filename": f"{app_id}.zip",
            "sha256": "d" * 64,
            "expires_in": 600,
        }

    def add_shop_app_to_group(
        self,
        auth_subject: str,
        app_id: str,
        version: str,
        group_id: str,
    ) -> dict[str, Any]:
        self.calls.append(("add", auth_subject, app_id, version, group_id))
        return {
            "app_id": "e" * 32,
            "group_id": group_id,
            "title": "放課後ねこ",
            "source_kind": "upload",
            "created_at": "2026-09-27T00:00:00Z",
            "owner_user_id": USER_ID,
            "editable": True,
            "source_revision": 1,
        }

    def create_shop_report(
        self,
        auth_subject: str,
        app_id: str,
        version: str,
        reason: str,
    ) -> dict[str, Any]:
        self.calls.append(("report", auth_subject, app_id, version, reason))
        return {
            "report_id": "e" * 32,
            "status": "received",
            "created_at": "2026-09-13T02:10:00Z",
        }

    def get_shop_thumbnail(self, app_id: str) -> tuple[bytes, str]:
        self.calls.append(("thumbnail", app_id))
        return b"RIFF\x00\x00\x00\x00WEBPicon", "image/webp"

    def get_shop_file(self, token: str, path: str) -> tuple[bytes, str]:
        self.calls.append(("content", token, path))
        return b"<h1>shop</h1>", "text/html; charset=utf-8"


def _event(
    method: str,
    path: str,
    *,
    subject: str | None = "girls-user-subject",
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context: dict[str, Any] = {
        "http": {"method": method},
        "domainName": "girls-api.example.com",
    }
    if subject is not None:
        context["authorizer"] = {"jwt": {"claims": {"sub": subject}}}
    event: dict[str, Any] = {
        "rawPath": path,
        "requestContext": context,
    }
    if body is not None:
        event["headers"] = {"content-type": "application/json"}
        event["body"] = json.dumps(body)
    return event


class HostedShopHandlerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.backend = FakeBackend()
        hosted_handler._BACKEND = self.backend
        hosted_shop_handler._BACKEND = self.backend

    def tearDown(self) -> None:
        hosted_handler._BACKEND = None
        hosted_shop_handler._BACKEND = None

    def test_list_is_global_public_shop_route(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event("GET", "/shop/apps"), None
        )
        self.assertEqual(response["statusCode"], 200)
        payload = json.loads(response["body"])
        self.assertEqual(payload["apps"][0]["app_id"], APP_ID)
        self.assertEqual(self.backend.calls, [("list",)])

    def test_guest_can_list_published_shop_apps_without_authentication(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event("GET", "/shop/apps", subject=None), None
        )
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(json.loads(response["body"])["apps"][0]["app_id"], APP_ID)
        self.assertEqual(self.backend.calls, [("list",)])

    def test_guest_can_read_shop_thumbnail_without_authentication(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event("GET", f"/shop/apps/{APP_ID}/thumbnail", subject=None), None
        )
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(self.backend.calls, [("thumbnail", APP_ID)])

    def test_guest_can_preview_published_files_without_authentication(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "GET",
                f"/shop/apps/{APP_ID}/preview/3/assets%2Fintro.html",
                subject=None,
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(
            self.backend.calls,
            [("preview", APP_ID, "3", "assets/intro.html")],
        )
        self.assertEqual(response["headers"]["content-type"], "text/html; charset=utf-8")

    def test_guest_preview_rejects_invalid_version_path(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "GET", f"/shop/apps/{APP_ID}/preview/03/index.html", subject=None
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 404)
        self.assertEqual(self.backend.calls, [])

    def test_guest_cannot_launch_shop_app(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event("POST", f"/shop/apps/{APP_ID}/launch", subject=None, body={"version": "3"}),
            None,
        )
        self.assertEqual(response["statusCode"], 401)
        self.assertEqual(self.backend.calls, [])

    def test_legacy_hosted_backend_is_promoted_before_first_shop_request(self) -> None:
        legacy_backend = object.__new__(HostedUserStateBackend)
        replacement = FakeBackend()
        hosted_handler._BACKEND = legacy_backend
        hosted_shop_handler._BACKEND = None

        with patch.object(
            HostedGirlsShopBackend,
            "from_environment",
            return_value=replacement,
        ) as factory:
            response = hosted_shop_handler.lambda_handler(
                _event("GET", "/shop/apps"), None
            )

        self.assertEqual(response["statusCode"], 200)
        self.assertIs(hosted_handler._BACKEND, replacement)
        self.assertIs(hosted_shop_handler._BACKEND, replacement)
        self.assertEqual(replacement.calls, [("list",)])
        factory.assert_called_once_with()

    def test_thumbnail_returns_binary_image(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event("GET", f"/shop/apps/{APP_ID}/thumbnail"),
            None,
        )
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(response["headers"]["content-type"], "image/webp")
        self.assertTrue(response["isBase64Encoded"])
        self.assertEqual(
            self.backend.calls,
            [("thumbnail", APP_ID)],
        )

    def test_launch_returns_content_and_isolated_runtime_token(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "POST",
                f"/shop/apps/{APP_ID}/launch",
                body={"version": "3"},
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 200)
        payload = json.loads(response["body"])
        self.assertEqual(
            payload["url"],
            "https://girls-api.example.com/shop/content/token-value-abcdefghijklmnopqrstuvwxyz/index.html",
        )
        self.assertEqual(
            payload["runtime_token"],
            "runtime-token-value-abcdefghijklmnopqrstuvwxyz",
        )
        self.assertEqual(payload["expires_in"], 600)
        self.assertEqual(
            self.backend.calls,
            [("launch", "girls-user-subject", APP_ID, "3")],
        )

    def test_launch_rejects_non_positive_decimal_version(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "POST",
                f"/shop/apps/{APP_ID}/launch",
                body={"version": "0"},
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 400)
        self.assertEqual(json.loads(response["body"])["error"], "invalid_shop_version")
        self.assertEqual(self.backend.calls, [])

    def test_add_copies_shop_app_into_selected_group(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "POST",
                f"/shop/apps/{APP_ID}/add",
                body={"version": "3", "group_id": GROUP_ID},
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 200)
        payload = json.loads(response["body"])
        self.assertEqual(payload["group_id"], GROUP_ID)
        self.assertEqual(
            self.backend.calls,
            [("add", "girls-user-subject", APP_ID, "3", GROUP_ID)],
        )

    def test_add_rejects_invalid_group_id_before_backend_call(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "POST",
                f"/shop/apps/{APP_ID}/add",
                body={"version": "3", "group_id": "not-a-group"},
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 400)
        self.assertEqual(json.loads(response["body"])["error"], "invalid_group_id")
        self.assertEqual(self.backend.calls, [])

    def test_visibility_has_no_group_id_in_route(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "PUT",
                f"/apps/{APP_ID}/shop-visibility",
                body={"visibility": "listed"},
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(
            self.backend.calls,
            [("visibility", "girls-user-subject", APP_ID, "listed")],
        )

    def test_report_requires_exact_fields(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "POST",
                f"/shop/apps/{APP_ID}/reports",
                body={"version": "3", "reason": "その他", "extra": True},
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 400)
        self.assertEqual(self.backend.calls, [])

    def test_shop_content_is_public_and_uses_shop_content_session(self) -> None:
        response = hosted_shop_handler.lambda_handler(
            _event(
                "GET",
                "/shop/content/token-value-abcdefghijklmnopqrstuvwxyz/assets/app.js",
                subject=None,
            ),
            None,
        )
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(
            self.backend.calls,
            [("content", "token-value-abcdefghijklmnopqrstuvwxyz", "assets/app.js")],
        )



class ShopCopyReuseTests(unittest.TestCase):
    """Exercise shop copy identity handling without mutating real storage."""

    def setUp(self) -> None:
        from copy import deepcopy
        from types import SimpleNamespace
        from hosted_shop_backend import HostedShopBackend
        from aws_backend import _string_attr
        from hosted_platform_backend import _number_attr

        self.shop_id = APP_ID
        self.group_id = GROUP_ID
        self.owner_id = USER_ID
        self.existing_id = "d" * 32
        self.zip_bytes = self._zip_bytes()
        self.source_sha256 = self._sha256(self.zip_bytes)
        self.existing = {
            "app_id": _string_attr(self.existing_id),
            "group_id": _string_attr(self.group_id),
            "owner_user_id": _string_attr(self.owner_id),
            "title": _string_attr("放課後ねこ"),
            "source_kind": _string_attr("upload"),
            "source_sha256": _string_attr(self.source_sha256),
            "source_revision": _number_attr(2),
            "editable": {"BOOL": True},
        }
        self._backend_type = HostedShopBackend
        self._string_attr = _string_attr
        self._number_attr = _number_attr
        self._deepcopy = deepcopy
        self._simple_namespace = SimpleNamespace

    @staticmethod
    def _zip_bytes() -> bytes:
        import io
        import zipfile
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("index.html", "<p>dress</p>")
        return buffer.getvalue()

    @staticmethod
    def _sha256(value: bytes) -> str:
        import hashlib
        return hashlib.sha256(value).hexdigest()

    def _backend(self, existing_items: list[dict[str, Any]]):
        test = self
        class FakeShopBackend(self._backend_type):
            def __init__(self):
                self._published_bucket = "published"
                self.items = test._deepcopy(existing_items)
                self.link_calls = 0
                self.read_zip_calls = 0

            def _user_by_auth_subject(self, subject):
                assert subject == "subject"
                return test._simple_namespace(user_id=test.owner_id)

            def _require_active_membership(self, user_id, group_id):
                assert (user_id, group_id) == (test.owner_id, test.group_id)

            def _current_shop_app(self, app_id):
                assert app_id == test.shop_id
                from hosted_catalog_backend import _files_json
                return {
                    "title": test._string_attr("放課後ねこ"),
                    "published_files_json": test._string_attr(
                        _files_json(["index.html"])
                    ),
                    "published_key": test._string_attr("published/item.zip"),
                    "published_sha256": test._string_attr("f" * 64),
                }

            def _assert_version(self, app, version):
                assert version == "1"

            def _group_app_items(self, group_id):
                assert group_id == test.group_id
                return self.items

            def _require_app_in_group(self, app_id, group_id):
                assert group_id == test.group_id
                return next(
                    item for item in self.items
                    if item["app_id"]["S"] == app_id
                )

            def _require_not_deleting(self, app):
                if "deletion_state" in app:
                    raise AssertionError("deleting app")

            def _read_zip_object(self, **kwargs):
                self.read_zip_calls += 1
                return (test.zip_bytes, ["index.html"], "unused")

            def _link_shop_copy(self, *, group_id, target_app_id, shop_app_id, shop_version):
                self.link_calls += 1
                assert (group_id, shop_app_id, shop_version) == (test.group_id, test.shop_id, 1)
                for item in self.items:
                    if item["app_id"]["S"] == target_app_id:
                        item["shop_source_app_id"] = test._string_attr(shop_app_id)
                        item["shop_source_version"] = test._number_attr(shop_version)

            def _get_item(self, *, pk, sk):
                if sk != "META":
                    raise AssertionError(sk)
                return next(
                    (item for item in self.items if f"APP#{item['app_id']['S']}" == pk),
                    None,
                )

            def _public_hosted_app(self, item):
                return {
                    "app_id": item["app_id"]["S"],
                    "group_id": item["group_id"]["S"],
                    "source_revision": int(item["source_revision"]["N"]),
                    "shop_source_app_id": item.get("shop_source_app_id", {}).get("S"),
                }

            def _require_app_capacity(self, group_id):
                raise AssertionError("must not create new app")

        return FakeShopBackend()

    def test_add_route_reuses_linked_copy_that_matches_upload_checksum(self):
        app = self._deepcopy(self.existing)
        app["source_revision"] = self._number_attr(1)
        app["shop_source_app_id"] = self._string_attr(self.shop_id)
        app["shop_source_version"] = self._number_attr(1)
        backend = self._backend([app])

        with patch.object(hosted_shop_handler, "_shared_backend", return_value=backend):
            response = hosted_shop_handler.lambda_handler(
                _event(
                    "POST",
                    f"/shop/apps/{self.shop_id}/add",
                    subject="subject",
                    body={"group_id": self.group_id, "version": "1"},
                ),
                None,
            )

        self.assertEqual(response["statusCode"], 200, response["body"])
        self.assertEqual(json.loads(response["body"])["app_id"], self.existing_id)
        self.assertEqual(backend.items, [app])
        self.assertEqual(backend.link_calls, 0)
        self.assertEqual(backend.read_zip_calls, 0)

    def test_unlinked_same_content_reuses_without_updating_source(self):
        backend = self._backend([self.existing])
        result = backend.add_shop_app_to_group(
            "subject", self.shop_id, "1", self.group_id
        )
        self.assertEqual(result["app_id"], self.existing_id)
        self.assertEqual(result["source_revision"], 2)
        self.assertEqual(result["shop_source_app_id"], self.shop_id)
        self.assertEqual(backend.link_calls, 1)

    def test_linked_edited_copy_reuses_without_reading_zip(self):
        app = self._deepcopy(self.existing)
        app["shop_source_app_id"] = self._string_attr(self.shop_id)
        app["shop_source_version"] = self._number_attr(1)
        app["source_sha256"] = self._string_attr("a" * 64)
        backend = self._backend([app])
        result = backend.add_shop_app_to_group(
            "subject", self.shop_id, "1", self.group_id
        )
        self.assertEqual(result["app_id"], self.existing_id)
        self.assertEqual(result["source_revision"], 2)
        self.assertEqual(backend.link_calls, 0)
        self.assertEqual(backend.read_zip_calls, 0)

    def test_ambiguous_linked_copies_fail_without_mutation(self):
        from errors import ApiProblem
        app = self._deepcopy(self.existing)
        app["shop_source_app_id"] = self._string_attr(self.shop_id)
        app["shop_source_version"] = self._number_attr(1)
        second = self._deepcopy(app)
        second["app_id"] = self._string_attr("e" * 32)
        backend = self._backend([app, second])
        with self.assertRaises(ApiProblem) as caught:
            backend.add_shop_app_to_group("subject", self.shop_id, "1", self.group_id)
        self.assertEqual(caught.exception.error, "ambiguous_shop_copy")
        self.assertEqual(backend.link_calls, 0)

    def test_same_title_without_verified_identity_fails(self):
        from errors import ApiProblem
        app = self._deepcopy(self.existing)
        app["source_sha256"] = self._string_attr("b" * 64)
        backend = self._backend([app])
        with self.assertRaises(ApiProblem) as caught:
            backend.add_shop_app_to_group("subject", self.shop_id, "1", self.group_id)
        self.assertEqual(caught.exception.error, "unverified_shop_copy_identity")
        self.assertEqual(backend.link_calls, 0)


if __name__ == "__main__":
    unittest.main()
