from __future__ import annotations

import hashlib
import io
import secrets
import time
import zipfile
from typing import Any
from urllib.parse import quote

from aws_backend import _item_string, _string_attr
from display_name_store import read_display_name
from errors import ApiProblem
from hosted_catalog_backend import _item_files, _optional_number, _optional_string
from hosted_platform_backend import _now_iso, _number_attr
from hosted_thumbnail import set_thumbnail, thumbnail_from_app
from hosted_package_manifest import read_package_manifest
from hosted_upload import (
    _owned_upload_apps,
    _optional_item_string,
    create_uploaded_app,
)
from hosted_user_state_backend import HostedUserStateBackend
from zip_upload_normalization import normalize_uploaded_zip

SHOP_CONTENT_SESSION_SECONDS = 10 * 60
SHOP_CONTENT_TTL_GRACE_SECONDS = 24 * 60 * 60
SHOP_DOWNLOAD_TTL_SECONDS = 10 * 60
SHOP_REPORT_REASONS = frozenset(
    {
        "不適切な表現・内容",
        "嫌がらせ・いじめ",
        "個人情報が含まれている",
        "危険な内容",
        "その他",
    }
)
SHOP_VISIBILITIES = frozenset({"listed", "unlisted"})


def _shop_download_filename(title: str, app_id: str) -> str:
    if not isinstance(title, str) or not title:
        raise ValueError("shop download title must be a non-empty string")
    if not isinstance(app_id, str) or not app_id:
        raise ValueError("shop download app_id must be a non-empty string")
    forbidden = '<>:"/\\|?*'
    sanitized = "".join(
        "_" if char in forbidden or ord(char) < 32 else char
        for char in title
    ).strip().rstrip(". ")
    if not sanitized:
        sanitized = f"minapp-{app_id[:8]}"
    return f"{sanitized}.zip"


def _shop_download_content_disposition(filename: str, app_id: str) -> str:
    ascii_fallback = f"minapp-{app_id}.zip"
    encoded = quote(filename, safe="")
    return (
        f'attachment; filename="{ascii_fallback}"; '
        f"filename*=UTF-8''{encoded}"
    )


class HostedShopBackend(HostedUserStateBackend):
    """Edition shop shared across every Hosted group in this deployment."""

    @staticmethod
    def _shop_visibility(app: dict[str, Any]) -> str:
        value = _optional_string(app, "shop_visibility")
        if value is None:
            return "unlisted"
        if value not in SHOP_VISIBILITIES:
            raise RuntimeError(f"Unsupported stored shop visibility: {value!r}")
        return value

    def _app_meta(self, app_id: str) -> dict[str, Any]:
        item = self._get_item(pk=f"APP#{app_id}", sk="META")
        if item is None:
            raise ApiProblem(404, "shop_app_not_found", "この作品はショップにありません。")
        self._require_not_deleting(item)
        return item

    def _current_shop_app(self, app_id: str) -> dict[str, Any]:
        app = self._app_meta(app_id)
        if self._shop_visibility(app) != "listed":
            raise ApiProblem(404, "shop_app_not_found", "この作品はショップに掲載されていません。")
        version = _optional_number(app, "published_version")
        key = _optional_string(app, "published_key")
        sha256 = _optional_string(app, "published_sha256")
        published_at = _optional_string(app, "published_at")
        if version is None or key is None or sha256 is None or published_at is None:
            raise ApiProblem(409, "app_unpublished", "この作品には公開版がありません。")
        _item_files(app, "published_files_json")
        return app

    def _shop_index_item(self, app: dict[str, Any], listed_at: str) -> dict[str, Any]:
        app_id = _item_string(app, "app_id")
        return {
            "pk": _string_attr("SHOP"),
            "sk": _string_attr(f"APP#{app_id}"),
            "entity": _string_attr("shop_listing"),
            "app_id": _string_attr(app_id),
            "owner_user_id": _string_attr(_item_string(app, "owner_user_id")),
            "listed_at": _string_attr(listed_at),
        }

    def list_shop_apps(self) -> list[dict[str, Any]]:
        response = self._dynamodb.query(
            TableName=self._table_name,
            KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
            ExpressionAttributeValues={
                ":pk": _string_attr("SHOP"),
                ":prefix": _string_attr("APP#"),
            },
            ConsistentRead=True,
        )
        result: list[dict[str, Any]] = []
        for index_item in self._query_items(response):
            if _item_string(index_item, "entity") != "shop_listing":
                raise RuntimeError("SHOP partition contains a non-shop-listing item")
            app_id = _item_string(index_item, "app_id")
            app = self._current_shop_app(app_id)
            if _item_string(index_item, "owner_user_id") != _item_string(app, "owner_user_id"):
                raise RuntimeError("SHOP listing owner does not match app metadata")
            owner = self._user_by_id(_item_string(app, "owner_user_id"))
            published_version = _optional_number(app, "published_version")
            published_at = _optional_string(app, "published_at")
            sha256 = _optional_string(app, "published_sha256")
            if published_version is None or published_at is None or sha256 is None:
                raise RuntimeError("Listed hosted app lost published metadata")
            thumbnail_path: str | None = None
            if app.get("thumbnail_bytes") is not None:
                thumbnail_from_app(app)
                thumbnail_path = f"/shop/apps/{app_id}/thumbnail"
            result.append(
                {
                    "app_id": app_id,
                    "version": str(published_version),
                    "title": _item_string(app, "title"),
                    "owner_user_id": owner.user_id,
                    "owner_display_name": read_display_name(self, owner.user_id) or "みんアプユーザー",
                    "published_at": published_at,
                    "sha256": sha256,
                    "thumbnail_path": thumbnail_path,
                }
            )
        result.sort(key=lambda app: (app["published_at"], app["app_id"]), reverse=True)
        return result

    def get_shop_thumbnail(self, app_id: str) -> tuple[bytes, str]:
        app = self._current_shop_app(app_id)
        return thumbnail_from_app(app)

    def set_shop_visibility(
        self,
        auth_subject: str,
        app_id: str,
        visibility: str,
    ) -> dict[str, Any]:
        if visibility not in SHOP_VISIBILITIES:
            raise ApiProblem(400, "invalid_shop_visibility", "visibility must be listed or unlisted.")
        user = self._user_by_auth_subject(auth_subject)
        app = self._app_meta(app_id)
        if _item_string(app, "owner_user_id") != user.user_id:
            raise ApiProblem(403, "forbidden", "この作品をショップ掲載する権限がありません。")
        group_id = _item_string(app, "group_id")
        self._require_active_membership(user.user_id, group_id)
        now = _now_iso()

        if visibility == "listed":
            version = _optional_number(app, "published_version")
            key = _optional_string(app, "published_key")
            sha256 = _optional_string(app, "published_sha256")
            if version is None or key is None or sha256 is None:
                raise ApiProblem(409, "app_unpublished", "公開済みの作品だけショップに掲載できます。")
            _item_files(app, "published_files_json")
            listing = self._shop_index_item(app, now)
            self._dynamodb.transact_write_items(
                TransactItems=[
                    self._shop_visibility_update(
                        pk=f"APP#{app_id}",
                        sk="META",
                        owner_user_id=user.user_id,
                        visibility="listed",
                        listed_at=now,
                    ),
                    self._shop_visibility_update(
                        pk=f"GROUP#{group_id}",
                        sk=f"APP#{app_id}",
                        owner_user_id=user.user_id,
                        visibility="listed",
                        listed_at=now,
                    ),
                    {"Put": {"TableName": self._table_name, "Item": listing}},
                ]
            )
        else:
            self._dynamodb.transact_write_items(
                TransactItems=[
                    self._shop_visibility_update(
                        pk=f"APP#{app_id}",
                        sk="META",
                        owner_user_id=user.user_id,
                        visibility="unlisted",
                        listed_at=None,
                    ),
                    self._shop_visibility_update(
                        pk=f"GROUP#{group_id}",
                        sk=f"APP#{app_id}",
                        owner_user_id=user.user_id,
                        visibility="unlisted",
                        listed_at=None,
                    ),
                    {
                        "Delete": {
                            "TableName": self._table_name,
                            "Key": {
                                "pk": _string_attr("SHOP"),
                                "sk": _string_attr(f"APP#{app_id}"),
                            },
                        }
                    },
                ]
            )
        return {"app_id": app_id, "shop_visibility": visibility}

    def _shop_visibility_update(
        self,
        *,
        pk: str,
        sk: str,
        owner_user_id: str,
        visibility: str,
        listed_at: str | None,
    ) -> dict[str, Any]:
        if visibility == "listed":
            if listed_at is None or not listed_at:
                raise ValueError("listed_at is required when visibility is listed")
            expression = "SET shop_visibility = :visibility, shop_listed_at = :listed_at"
            values = {
                ":visibility": _string_attr(visibility),
                ":listed_at": _string_attr(listed_at),
                ":owner": _string_attr(owner_user_id),
            }
        elif visibility == "unlisted":
            if listed_at is not None:
                raise ValueError("listed_at must be None when visibility is unlisted")
            expression = "SET shop_visibility = :visibility REMOVE shop_listed_at"
            values = {
                ":visibility": _string_attr(visibility),
                ":owner": _string_attr(owner_user_id),
            }
        else:
            raise ValueError(f"unsupported shop visibility: {visibility!r}")
        return {
            "Update": {
                "TableName": self._table_name,
                "Key": {"pk": _string_attr(pk), "sk": _string_attr(sk)},
                "UpdateExpression": expression,
                "ConditionExpression": "owner_user_id = :owner AND attribute_not_exists(deletion_state)",
                "ExpressionAttributeValues": values,
            }
        }

    @staticmethod
    def _assert_version(app: dict[str, Any], version: str) -> int:
        current = _optional_number(app, "published_version")
        if current is None:
            raise ApiProblem(409, "app_unpublished", "この作品には公開版がありません。")
        if version != str(current):
            raise ApiProblem(409, "shop_version_stale", "ショップの作品が更新されました。一覧を更新してください。")
        return current

    def create_shop_launch(self, auth_subject: str, app_id: str, version: str) -> dict[str, Any]:
        user = self._user_by_auth_subject(auth_subject)
        app = self._current_shop_app(app_id)
        published_version = self._assert_version(app, version)
        files = _item_files(app, "published_files_json")
        if "index.html" not in files:
            raise RuntimeError("Listed hosted app has no index.html")
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        expires_at = int(time.time()) + SHOP_CONTENT_SESSION_SECONDS
        item = {
            "pk": _string_attr(f"SHOPCONTENT#{token_hash}"),
            "sk": _string_attr("META"),
            "entity": _string_attr("shop_content_session"),
            "issued_to_user_id": _string_attr(user.user_id),
            "app_id": _string_attr(app_id),
            "published_version": _number_attr(published_version),
            "published_key": _string_attr(_item_string(app, "published_key")),
            "published_sha256": _string_attr(_item_string(app, "published_sha256")),
            "published_files_json": _string_attr(_item_string(app, "published_files_json")),
            "expires_at_epoch": _number_attr(expires_at),
            "ttl_epoch": _number_attr(expires_at + SHOP_CONTENT_TTL_GRACE_SECONDS),
        }
        self._transact_put_new([item])
        return {
            "content_path": f"/shop/content/{token}/index.html",
            "expires_in": SHOP_CONTENT_SESSION_SECONDS,
        }

    def get_shop_file(self, token: str, path: str) -> tuple[bytes, str]:
        if not isinstance(token, str) or not token or len(token) > 128:
            raise ApiProblem(404, "shop_content_not_found", "Shop content was not found.")
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        session = self._get_item(pk=f"SHOPCONTENT#{token_hash}", sk="META")
        if session is None or (_optional_number(session, "expires_at_epoch") or 0) <= int(time.time()):
            raise ApiProblem(404, "shop_content_not_found", "Shop content was not found.")

        app_id = _item_string(session, "app_id")
        self._current_shop_app(app_id)
        return self._read_shop_published_file(session, path)

    def get_shop_preview_file(
        self, app_id: str, version: str, path: str
    ) -> tuple[bytes, str]:
        # Public previews can only read the exact currently listed version.
        # They do not create runtime or user-specific server-side state.
        app = self._current_shop_app(app_id)
        self._assert_version(app, version)
        return self._read_shop_published_file(app, path)

    def _read_shop_published_file(
        self, published: dict[str, Any], path: str
    ) -> tuple[bytes, str]:
        normalized = self._normalize_content_path(path)
        expected_files = _item_files(published, "published_files_json")
        if normalized not in expected_files:
            raise ApiProblem(404, "shop_file_not_found", "Shop file was not found.")
        zip_bytes, actual_files, _ = self._read_zip_object(
            bucket=self._published_bucket,
            key=_item_string(published, "published_key"),
            expected_sha256=_item_string(published, "published_sha256"),
        )
        if actual_files != expected_files:
            raise RuntimeError("Shop ZIP manifest does not match published metadata")
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
            try:
                return archive.read(normalized), self._content_type(normalized)
            except KeyError as exc:
                raise ApiProblem(404, "shop_file_not_found", "Shop file was not found.") from exc

    @staticmethod
    def _content_type(path: str) -> str:
        from app_zip import content_type

        return content_type(path)

    def create_shop_download(self, auth_subject: str, app_id: str, version: str) -> dict[str, Any]:
        self._user_by_auth_subject(auth_subject)
        app = self._current_shop_app(app_id)
        self._assert_version(app, version)
        key = _item_string(app, "published_key")
        sha256 = _item_string(app, "published_sha256")
        filename = _shop_download_filename(_item_string(app, "title"), app_id)
        content_disposition = _shop_download_content_disposition(filename, app_id)
        url = self._s3.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self._published_bucket,
                "Key": key,
                "ResponseContentType": "application/zip",
                "ResponseContentDisposition": content_disposition,
            },
            ExpiresIn=SHOP_DOWNLOAD_TTL_SECONDS,
        )
        if not isinstance(url, str) or not url.startswith("https://"):
            raise RuntimeError("S3 did not return an HTTPS presigned URL")
        return {
            "url": url,
            "filename": filename,
            "sha256": sha256,
            "expires_in": SHOP_DOWNLOAD_TTL_SECONDS,
        }

    def _link_shop_copy(
        self,
        *,
        group_id: str,
        target_app_id: str,
        shop_app_id: str,
        shop_version: int,
    ) -> None:
        values = {
            ":shop_app_id": _string_attr(shop_app_id),
            ":shop_version": _number_attr(shop_version),
        }
        self._dynamodb.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": self._table_name,
                        "Key": {
                            "pk": _string_attr(f"APP#{target_app_id}"),
                            "sk": _string_attr("META"),
                        },
                        "UpdateExpression": (
                            "SET shop_source_app_id = :shop_app_id, "
                            "shop_source_version = :shop_version"
                        ),
                        "ConditionExpression": (
                            "attribute_exists(pk) AND attribute_not_exists(deletion_state)"
                        ),
                        "ExpressionAttributeValues": values,
                    }
                },
                {
                    "Update": {
                        "TableName": self._table_name,
                        "Key": {
                            "pk": _string_attr(f"GROUP#{group_id}"),
                            "sk": _string_attr(f"APP#{target_app_id}"),
                        },
                        "UpdateExpression": (
                            "SET shop_source_app_id = :shop_app_id, "
                            "shop_source_version = :shop_version"
                        ),
                        "ConditionExpression": (
                            "attribute_exists(pk) AND attribute_not_exists(deletion_state)"
                        ),
                        "ExpressionAttributeValues": values,
                    }
                },
            ]
        )

    def add_shop_app_to_group(
        self,
        auth_subject: str,
        app_id: str,
        version: str,
        group_id: str,
    ) -> dict[str, Any]:
        user = self._user_by_auth_subject(auth_subject)
        self._require_active_membership(user.user_id, group_id)
        app = self._current_shop_app(app_id)
        self._assert_version(app, version)

        # A linked copy is authoritative, even when its source has since been
        # edited or renamed. Never overwrite a user's edits on shop re-add.
        linked = [
            item
            for item in _owned_upload_apps(self, user.user_id, group_id)
            if _optional_item_string(item, "shop_source_app_id") == app_id
        ]
        if len(linked) > 1:
            raise ApiProblem(
                409,
                "ambiguous_shop_copy",
                "同じショップ作品のコピーが複数あるため、自動選択できません。",
            )
        if linked:
            linked_id = _item_string(linked[0], "app_id")
            existing_meta = self._require_app_in_group(linked_id, group_id)
            self._require_not_deleting(existing_meta)
            return self._public_hosted_app(existing_meta)

        expected_files = _item_files(app, "published_files_json")
        zip_bytes, actual_files, _ = self._read_zip_object(
            bucket=self._published_bucket,
            key=_item_string(app, "published_key"),
            expected_sha256=_item_string(app, "published_sha256"),
        )
        if actual_files != expected_files:
            raise RuntimeError("Shop ZIP manifest does not match published metadata")

        # The legacy copy may not have shop provenance yet. Resolve its
        # package/content identity without updating its source or thumbnail.
        normalized_zip, _ = normalize_uploaded_zip(zip_bytes)
        package = read_package_manifest(normalized_zip)
        normalized_sha = hashlib.sha256(normalized_zip).hexdigest()
        title = _item_string(app, "title")
        candidates = _owned_upload_apps(self, user.user_id, group_id)
        # Match only proven identity. A same-title app alone is not evidence
        # that its source belongs to this shop listing.
        package_matches = (
            [
                item
                for item in candidates
                if _optional_item_string(item, "package_id") == package.package_id
            ]
            if package is not None
            else []
        )
        content_matches = [
            item
            for item in candidates
            if _optional_item_string(item, "source_sha256") == normalized_sha
        ]
        matched_ids = {
            _item_string(item, "app_id")
            for item in [*package_matches, *content_matches]
        }
        if len(matched_ids) > 1:
            raise ApiProblem(
                409,
                "ambiguous_shop_copy",
                "同じショップ作品に一致するアプリが複数あるため、自動選択できません。",
            )
        existing = next(
            (
                item
                for item in candidates
                if _item_string(item, "app_id") in matched_ids
            ),
            None,
        )
        if existing is None and any(
            _item_string(item, "title") == title for item in candidates
        ):
            raise ApiProblem(
                409,
                "unverified_shop_copy_identity",
                "同じ名前のアプリがありますが、同一作品と確認できないため自動選択できません。",
            )

        if existing is not None:
            existing_id = _item_string(existing, "app_id")
            # Keep edited copies untouched and never link unrelated package IDs.
            # Matching the package identity is enough to reuse a copy, even
            # after its source was deliberately customized.
            existing_meta = self._require_app_in_group(existing_id, group_id)
            self._require_not_deleting(existing_meta)
            provenance = _optional_item_string(existing, "shop_source_app_id")
            if provenance is not None and provenance != app_id:
                raise ApiProblem(
                    409,
                    "shop_copy_provenance_conflict",
                    "既存アプリは別のショップ作品に紐づいているため、自動選択できません。",
                )
            if provenance is None:
                self._link_shop_copy(
                    group_id=group_id,
                    target_app_id=existing_id,
                    shop_app_id=app_id,
                    shop_version=int(version),
                )
            refreshed = self._get_item(pk=f"APP#{existing_id}", sk="META")
            if refreshed is None:
                raise RuntimeError("Shop copy disappeared after provenance update")
            return self._public_hosted_app(refreshed)

        created = create_uploaded_app(
            self,
            auth_subject,
            group_id,
            _item_string(app, "title"),
            zip_bytes,
            reject_existing=True,
        )
        target_app_id = created["app_id"]
        self._link_shop_copy(
            group_id=group_id,
            target_app_id=target_app_id,
            shop_app_id=app_id,
            shop_version=int(version),
        )
        if app.get("thumbnail_bytes") is not None:
            thumbnail_bytes, thumbnail_content_type = thumbnail_from_app(app)
            set_thumbnail(
                self,
                auth_subject,
                target_app_id,
                data=thumbnail_bytes,
                content_type=thumbnail_content_type,
            )
        refreshed = self._get_item(pk=f"APP#{target_app_id}", sk="META")
        if refreshed is None:
            raise RuntimeError("Shop copy disappeared after provenance update")
        return self._public_hosted_app(refreshed)

    def sync_shop_thumbnail_to_group_app(
        self,
        auth_subject: str,
        app_id: str,
        version: str,
        group_id: str,
        target_app_id: str,
    ) -> dict[str, Any]:
        user = self._user_by_auth_subject(auth_subject)
        self._require_active_membership(user.user_id, group_id)

        shop_app = self._current_shop_app(app_id)
        self._assert_version(shop_app, version)
        target = self._require_app_in_group(target_app_id, group_id)
        self._require_not_deleting(target)

        if _optional_string(target, "source_kind") != "upload":
            raise ApiProblem(
                409,
                "shop_copy_not_editable_upload",
                "このアプリはショップから追加した編集可能コピーとして確認できません。",
            )
        if target.get("editable", {}).get("BOOL") is not True:
            raise ApiProblem(
                409,
                "shop_copy_not_editable_upload",
                "このアプリはショップから追加した編集可能コピーとして確認できません。",
            )
        if _item_string(target, "owner_user_id") != user.user_id:
            raise ApiProblem(403, "forbidden", "このアプリのアイコンを変更する権限がありません。")
        if _item_string(target, "title") != _item_string(shop_app, "title"):
            raise ApiProblem(
                409,
                "shop_copy_title_changed",
                "ショップ作品と既存アプリの名前が一致しないため、アイコン同期を中止しました。",
            )

        expected_files = _item_files(shop_app, "published_files_json")
        zip_bytes, actual_files, _ = self._read_zip_object(
            bucket=self._published_bucket,
            key=_item_string(shop_app, "published_key"),
            expected_sha256=_item_string(shop_app, "published_sha256"),
        )
        if actual_files != expected_files:
            raise RuntimeError("Shop ZIP manifest does not match published metadata")
        normalized_zip, _ = normalize_uploaded_zip(zip_bytes)
        shop_source_sha256 = hashlib.sha256(normalized_zip).hexdigest()
        target_source_sha256 = _optional_string(target, "source_sha256")
        if target_source_sha256 != shop_source_sha256:
            raise ApiProblem(
                409,
                "shop_copy_source_changed",
                "既存アプリの内容がショップ作品と異なるため、アイコンだけを自動同期できません。",
            )

        self._link_shop_copy(
            group_id=group_id,
            target_app_id=target_app_id,
            shop_app_id=app_id,
            shop_version=int(version),
        )
        if shop_app.get("thumbnail_bytes") is not None:
            thumbnail_bytes, thumbnail_content_type = thumbnail_from_app(shop_app)
            synced = set_thumbnail(
                self,
                auth_subject,
                target_app_id,
                data=thumbnail_bytes,
                content_type=thumbnail_content_type,
            )
            if synced["app_id"] != target_app_id:
                raise RuntimeError("Thumbnail sync changed the target app scope")

        refreshed = self._get_item(pk=f"APP#{target_app_id}", sk="META")
        if refreshed is None:
            raise RuntimeError("Shop copy disappeared after artwork sync")
        return self._public_hosted_app(refreshed)

    def create_shop_report(
        self,
        auth_subject: str,
        app_id: str,
        version: str,
        reason: str,
    ) -> dict[str, Any]:
        if reason not in SHOP_REPORT_REASONS:
            raise ApiProblem(400, "invalid_report_reason", "報告理由が不正です。")
        reporter = self._user_by_auth_subject(auth_subject)
        app = self._current_shop_app(app_id)
        published_version = self._assert_version(app, version)
        report_id = secrets.token_hex(16)
        created_at = _now_iso()
        item = {
            "pk": _string_attr(f"REPORT#{report_id}"),
            "sk": _string_attr("META"),
            "entity": _string_attr("ugc_report"),
            "report_id": _string_attr(report_id),
            "app_id": _string_attr(app_id),
            "published_version": _number_attr(published_version),
            "group_id": _string_attr(_item_string(app, "group_id")),
            "reported_owner_user_id": _string_attr(_item_string(app, "owner_user_id")),
            "reported_by_user_id": _string_attr(reporter.user_id),
            "reason": _string_attr(reason),
            "status": _string_attr("open"),
            "source": _string_attr("hosted_shop"),
            "created_at": _string_attr(created_at),
        }
        self._transact_put_new([item])
        return {"report_id": report_id, "status": "received", "created_at": created_at}

    def list_group_apps(self, auth_subject: str, group_id: str) -> list[dict[str, Any]]:
        apps = super().list_group_apps(auth_subject, group_id)
        result: list[dict[str, Any]] = []
        for app in apps:
            app_id = app.get("app_id")
            if not isinstance(app_id, str) or not app_id:
                raise RuntimeError("Hosted group app has invalid app_id")
            meta = self._app_meta(app_id)
            enriched = dict(app)
            enriched["shop_visibility"] = self._shop_visibility(meta)
            result.append(enriched)
        return result

    def _delete_hosted_app_authorized(self, group_id: str, app_id: str) -> None:
        app = self._get_item(pk=f"APP#{app_id}", sk="META")
        if app is not None and self._shop_visibility(app) == "listed":
            owner_user_id = _item_string(app, "owner_user_id")
            self._dynamodb.transact_write_items(
                TransactItems=[
                    self._shop_visibility_update(
                        pk=f"APP#{app_id}",
                        sk="META",
                        owner_user_id=owner_user_id,
                        visibility="unlisted",
                        listed_at=None,
                    ),
                    self._shop_visibility_update(
                        pk=f"GROUP#{group_id}",
                        sk=f"APP#{app_id}",
                        owner_user_id=owner_user_id,
                        visibility="unlisted",
                        listed_at=None,
                    ),
                    {
                        "Delete": {
                            "TableName": self._table_name,
                            "Key": {
                                "pk": _string_attr("SHOP"),
                                "sk": _string_attr(f"APP#{app_id}"),
                            },
                        }
                    },
                ]
            )
        super()._delete_hosted_app_authorized(group_id, app_id)
