from __future__ import annotations

import logging
import re
from typing import Any

import handler
import hosted_authoring_capability_entry
import hosted_authoring_delete_entry
import hosted_authoring_entry
import hosted_authoring_publish_entry
import hosted_display_name_handler
import hosted_entry
import hosted_handler
import hosted_preview_state_entry
import hosted_shop_handler
import hosted_user_state_entry
from abuse_guard import get_abuse_guard, source_ip_from_event
from auth_refresh import refresh_access_token
from errors import ApiProblem
from handler import (
    _auth_subject,
    _json_body,
    _json_response,
    _login_id,
    _password,
    _query_parameters,
    _raw_path,
    _request_method,
    _require_fields,
    _required_string,
)
from hosted_anonymous import start_anonymous_session
from hosted_backend import HOSTED_EDITION_ID

_LOGGER = logging.getLogger(__name__)
_GROUP_SETTINGS_RE = re.compile(r"^/hosted/groups/[0-9a-f]{32}$")


def _guard_login(event: dict[str, Any]) -> None:
    payload = _json_body(event)
    _require_fields(payload, required={"login_id", "password"})
    login_id = _login_id(payload)
    _password(payload, "password")
    get_abuse_guard().check(
        "login",
        source_ip=source_ip_from_event(event),
        login_id=login_id,
    )


def _guard_register(event: dict[str, Any]) -> None:
    payload = _json_body(event)
    _require_fields(
        payload,
        required={
            "login_id",
            "password",
            "terms_version",
            "privacy_version",
            "terms_accepted",
            "privacy_accepted",
        },
    )
    login_id = _login_id(payload)
    _password(payload, "password")
    hosted_handler._registration_legal_versions(payload)
    get_abuse_guard().check(
        "register",
        source_ip=source_ip_from_event(event),
        login_id=login_id,
    )


def _guard_recover(event: dict[str, Any]) -> None:
    payload = _json_body(event)
    _require_fields(payload, required={"login_id", "recovery_code", "new_password"})
    login_id = _login_id(payload)
    hosted_handler._recovery_code(payload)
    _password(payload, "new_password")
    get_abuse_guard().check(
        "recover",
        source_ip=source_ip_from_event(event),
        login_id=login_id,
    )


def _handle_refresh(event: dict[str, Any]) -> dict[str, Any]:
    payload = _json_body(event)
    _require_fields(payload, required={"refresh_token"})
    refresh_token = _required_string(
        payload,
        "refresh_token",
        min_length=1,
        max_length=8192,
    )
    return _json_response(200, refresh_access_token(refresh_token))


def _handle_anonymous(event: dict[str, Any], path: str) -> dict[str, Any]:
    if HOSTED_EDITION_ID != "girls":
        raise ApiProblem(404, "not_found", "この機能は利用できません。")
    if path == "/hosted/account/anonymous":
        payload = _json_body(event)
        _require_fields(payload, required={"installation_id", "secret", "resume_only"})
        installation_id = payload["installation_id"]
        secret = payload["secret"]
        resume_only = payload["resume_only"]
        if (not isinstance(resume_only, bool)
                or not isinstance(installation_id, str) or not re.fullmatch(r"[0-9a-f]{32}", installation_id)
                or not isinstance(secret, str) or not re.fullmatch(r"[0-9a-f]{64}", secret)):
            raise ApiProblem(400, "invalid_request", "匿名セッションの認証情報が不正です。")
        get_abuse_guard().check(
            "anonymous_start", source_ip=source_ip_from_event(event), login_id=installation_id,
        )
        return _json_response(200, start_anonymous_session(
            hosted_shop_handler._shared_backend(), installation_id, secret, resume_only=resume_only,
        ))

    subject = _auth_subject(event)
    _guard_register(event)
    payload = _json_body(event)
    terms, privacy = hosted_handler._registration_legal_versions(payload)
    return _json_response(201, hosted_shop_handler._shared_backend().register(
        _login_id(payload), _password(payload, "password"), terms, privacy,
        anonymous_subject=subject,
    ))


def api_lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise TypeError("event must be a dictionary")
    try:
        method = _request_method(event)
        path = _raw_path(event)
        if method == "POST" and path == "/auth/refresh":
            return _handle_refresh(event)
        if method == "POST" and path == "/auth/login":
            _guard_login(event)
        return handler.lambda_handler(event, context)
    except ApiProblem as exc:
        _LOGGER.info(
            "abuse_api_problem status=%s error=%s path=%s",
            exc.status_code,
            exc.error,
            event.get("rawPath"),
        )
        return _json_response(exc.status_code, {"error": exc.error, "message": exc.message})


def hosted_lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise TypeError("event must be a dictionary")
    try:
        method = _request_method(event)
        path = _raw_path(event)
        if method == "POST" and path in {"/hosted/account/anonymous", "/hosted/account/register"}:
            return _handle_anonymous(event, path)
        if method == "GET" and path == "/hosted/groups" and HOSTED_EDITION_ID == "girls":
            include_workspace = _query_parameters(event).get("include_personal_workspace")
            if include_workspace is not None:
                if include_workspace != "true":
                    raise ApiProblem(400, "invalid_request", "保存領域の取得指定が不正です。")
                subject = _auth_subject(event)
                groups = hosted_shop_handler._shared_backend().list_groups_with_personal_workspace(subject)
                return _json_response(200, {"groups": groups})
        user_state_response = hosted_user_state_entry.handle_request(event)
        if user_state_response is not None:
            return user_state_response

        preview_state_response = hosted_preview_state_entry.handle_request(event)
        if preview_state_response is not None:
            return preview_state_response

        display_name_response = hosted_display_name_handler.handle_request(event)
        if display_name_response is not None:
            return display_name_response

        authoring_capability_response = hosted_authoring_capability_entry.handle_request(event)
        if authoring_capability_response is not None:
            return authoring_capability_response

        authoring_publish_response = hosted_authoring_publish_entry.handle_request(event)
        if authoring_publish_response is not None:
            return authoring_publish_response

        authoring_delete_response = hosted_authoring_delete_entry.handle_request(event)
        if authoring_delete_response is not None:
            return authoring_delete_response

        authoring_response = hosted_authoring_entry.handle_request(event)
        if authoring_response is not None:
            return authoring_response

        # abuse_handlers_override.tf makes this function the deployed Hosted
        # Lambda entrypoint. Shop routes and the group-settings route therefore
        # have to be composed here; otherwise they fall through hosted_entry ->
        # hosted_handler and return the generic Hosted 404 without ever reaching
        # hosted_shop_handler.
        if (
            path == "/shop/apps"
            or path.startswith("/shop/apps/")
            or path.startswith("/shop/content/")
            or (path.startswith("/apps/") and path.endswith("/shop-visibility"))
            or (
                method == "PATCH"
                and _GROUP_SETTINGS_RE.fullmatch(path) is not None
            )
        ):
            return hosted_shop_handler.lambda_handler(event, context)

        if method == "POST" and path == "/hosted/register":
            _guard_register(event)
        elif method == "POST" and path == "/hosted/recover":
            _guard_recover(event)
        # Delegate non-Shop Hosted requests through hosted_entry so the newer
        # launch-session and app-management interceptors remain reachable
        # without bypassing the existing register/recover abuse guards.
        return hosted_entry.lambda_handler(event, context)
    except ApiProblem as exc:
        _LOGGER.info(
            "hosted_abuse_api_problem status=%s error=%s path=%s",
            exc.status_code,
            exc.error,
            event.get("rawPath"),
        )
        return _json_response(exc.status_code, {"error": exc.error, "message": exc.message})
