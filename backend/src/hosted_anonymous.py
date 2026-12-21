from __future__ import annotations

import uuid
from typing import Any

from aws_backend import _User, _aws_error_code, _item_string, _string_attr
from errors import ApiProblem


WORKSPACE_NAME = "わたしの作業スペース"


def start_anonymous_session(
    backend: Any, installation_id: str, secret: str, *, resume_only: bool = False,
) -> dict[str, Any]:
    # This namespace is outside the accepted format for registered login IDs.
    login_id = f"guest_{installation_id}"
    temporary_password = f"Temp1!{secret}"
    password = f"Guest1!{secret}"
    if not resume_only:
        try:
            backend._cognito.admin_create_user(
                UserPoolId=backend._user_pool_id,
                Username=login_id,
                TemporaryPassword=temporary_password,
                MessageAction="SUPPRESS",
            )
        except Exception as exc:
            if _aws_error_code(exc) != "UsernameExistsException":
                raise

    try:
        session = backend.login(login_id, password)
    except ApiProblem as exc:
        if resume_only or exc.error != "invalid_credentials":
            raise
        # Complete an interrupted first-time sign-in only after Cognito checks
        # the original temporary password. Knowing the installation ID is insufficient.
        challenge = backend.login(login_id, temporary_password)
        if challenge["state"] != "new_password_required":
            raise RuntimeError("Anonymous temporary credential did not produce a password challenge")
        session = backend.complete_new_password(login_id, password, challenge["session"])
    if session["state"] != "authenticated" or not session.get("refresh_token"):
        raise RuntimeError("Anonymous sign-in did not return a refreshable session")

    subject = backend._cognito_subject(login_id)
    profile = backend._get_item(pk=f"AUTH#{subject}", sk="PROFILE")
    if resume_only and profile is None:
        raise ApiProblem(403, "account_not_provisioned", "以前の作業スペースを確認できません。")
    if profile is None:
        user = _User(
            user_id=uuid.uuid4().hex,
            auth_subject=subject,
            login_id=login_id,
            role="user",
            status="active",
            is_anonymous=True,
        )
        auth_item = backend._auth_item(user)
        user_item = backend._user_item(user)
        for item in (auth_item, user_item):
            item["is_anonymous"] = {"BOOL": True}

        # Same IDs and memberships are kept during account registration.
        group_pk = f"GROUP#{user.user_id}"
        group = {
            "pk": _string_attr(group_pk),
            "sk": _string_attr("META"),
            "entity": _string_attr("group"),
            "group_id": _string_attr(user.user_id),
            "name": _string_attr(WORKSPACE_NAME),
            "created_by": _string_attr(user.user_id),
            "visibility": _string_attr("private"),
        }
        membership = {
            "user": user, "group_id": user.user_id, "group_name": WORKSPACE_NAME,
            "role": "owner",
        }
        try:
            backend._transact_put_new([
                auth_item, user_item, group,
                backend._membership_item(pk=group_pk, sk=f"MEMBER#{user.user_id}", **membership),
                backend._membership_item(pk=f"USER#{user.user_id}", sk=group_pk, **membership),
            ])
        except Exception as exc:
            if _aws_error_code(exc) != "TransactionCanceledException":
                raise
            profile = backend._get_item(pk=f"AUTH#{subject}", sk="PROFILE")
            if profile is None:
                raise
        else:
            profile = auth_item

    if _item_string(profile, "status") == "converted":
        raise ApiProblem(409, "anonymous_account_converted", "登録したIDでログインしてください。")
    user = backend._user_from_item(profile)
    if not user.is_anonymous or user.login_id != login_id:
        raise RuntimeError("Anonymous sign-in returned an unexpected identity")
    return session
