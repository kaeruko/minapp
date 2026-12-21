from __future__ import annotations

import hashlib
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from aws_backend import (
    AwsBackend,
    _User,
    _aws_error_code,
    _item_string,
    _string_attr,
)
from errors import ApiProblem

MAX_GROUPS_PER_USER = 20
MAX_MEMBERS_PER_GROUP = 20
HOSTED_EDITION_ID = os.environ.get("HOSTED_EDITION_ID", "girls")
_HOSTED_COMMUNITIES = {
    "girls": ("00000000000000000000000000000001", "みんなの広場"),
    "kobo": ("00000000000000000000000000000002", "みんなの工房"),
}
if HOSTED_EDITION_ID not in _HOSTED_COMMUNITIES:
    raise RuntimeError(f"Unsupported HOSTED_EDITION_ID: {HOSTED_EDITION_ID!r}")
HOSTED_COMMUNITY_GROUP_ID, HOSTED_COMMUNITY_GROUP_NAME = _HOSTED_COMMUNITIES[
    HOSTED_EDITION_ID
]
INVITE_TTL_SECONDS = 7 * 24 * 60 * 60
PERMANENT_GROUP_ID_EXPIRES_AT_EPOCH = 253402300799
PERMANENT_GROUP_ID_EXPIRES_AT = "9999-12-31T23:59:59Z"
_INVITE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_INVITE_CODE_RE = re.compile(r"^[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{12}$")


def _number_attr(value: int) -> dict[str, str]:
    if not isinstance(value, int):
        raise TypeError("DynamoDB number must be an integer")
    return {"N": str(value)}


def require_registered(user: _User) -> None:
    if user.is_anonymous:
        raise ApiProblem(
            403, "registration_required", "この操作にはアカウント登録が必要です。Girlsの設定から登録できます。",
        )


def _item_number(item: dict[str, Any], key: str) -> int:
    raw = item.get(key)
    if not isinstance(raw, dict):
        raise RuntimeError(f"DynamoDB item is missing number attribute {key!r}")
    value = raw.get("N")
    if not isinstance(value, str):
        raise RuntimeError(f"DynamoDB attribute {key!r} is not a number")
    try:
        return int(value)
    except ValueError as exc:
        raise RuntimeError(f"DynamoDB attribute {key!r} is not an integer") from exc


def _optional_item_string(item: dict[str, Any], key: str) -> str | None:
    raw = item.get(key)
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise RuntimeError(f"DynamoDB item has invalid optional string attribute {key!r}")
    value = raw.get("S")
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"DynamoDB optional attribute {key!r} is not a non-empty string")
    return value


def _now_epoch() -> int:
    return int(time.time())


def _iso_from_epoch(value: int) -> str:
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _new_invite_code() -> str:
    compact = "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(12))
    return f"{compact[:4]}-{compact[4:8]}-{compact[8:]}"


def _normalize_invite_code(code: str) -> str:
    if not isinstance(code, str):
        raise TypeError("invite code must be a string")
    compact = code.strip().upper().replace("-", "")
    if _INVITE_CODE_RE.fullmatch(compact) is None:
        raise ApiProblem(400, "invalid_invite_code", "グループIDの形式が正しくありません。")
    return compact


def _invite_hash(code: str) -> str:
    return hashlib.sha256(_normalize_invite_code(code).encode("ascii")).hexdigest()


def _permanent_group_id_payload(group_id: str, code: str) -> dict[str, Any]:
    # Keep the legacy response fields until the mobile API protocol is revised.
    # Authorization never checks this sentinel expiry; the group ID is permanent.
    return {
        "group_id": group_id,
        "code": code,
        # Windows' C runtime cannot convert the year-9999 sentinel with
        # datetime.fromtimestamp. The protocol value itself is fixed.
        "expires_at": PERMANENT_GROUP_ID_EXPIRES_AT,
        "valid_for_seconds": max(1, PERMANENT_GROUP_ID_EXPIRES_AT_EPOCH - _now_epoch()),
    }


class HostedAwsBackend(AwsBackend):
    """BtoC/shared-tenant identity and group operations.

    Global users have role ``user``. Human sharing permissions live in Membership
    rows with role ``owner`` or ``member``. This is deliberately separate from
    the dedicated-school ``teacher``/``student`` model.
    """

    @staticmethod
    def _community_group() -> dict[str, str]:
        return {
            "group_id": HOSTED_COMMUNITY_GROUP_ID,
            "name": HOSTED_COMMUNITY_GROUP_NAME,
            "role": "member",
            "status": "active",
        }

    @staticmethod
    def _community_membership(user_id: str) -> dict[str, Any]:
        if not isinstance(user_id, str) or not user_id:
            raise ValueError("community membership requires a user id")
        return {
            "entity": _string_attr("community_membership"),
            "group_id": _string_attr(HOSTED_COMMUNITY_GROUP_ID),
            "group_name": _string_attr(HOSTED_COMMUNITY_GROUP_NAME),
            "user_id": _string_attr(user_id),
            "role": _string_attr("member"),
            "status": _string_attr("active"),
        }

    def _list_groups_for_user(self, user_id: str) -> list[dict[str, Any]]:
        private_groups = super()._list_groups_for_user(user_id)
        if any(
            group.get("group_id") == HOSTED_COMMUNITY_GROUP_ID
            for group in private_groups
        ):
            raise RuntimeError("Community space must not have membership rows")
        return [self._community_group(), *private_groups]

    def list_groups_with_personal_workspace(self, auth_subject: str) -> list[dict[str, Any]]:
        user = self._user_by_auth_subject(auth_subject)
        groups = self._list_groups_for_user(user.user_id)
        for group in groups:
            if group["group_id"] == user.user_id and group["role"] == "owner":
                group["personal_workspace"] = True
        return groups

    def _user_from_item(self, item: dict[str, Any]) -> _User:
        anonymous = item.get("is_anonymous", {"BOOL": False}).get("BOOL")
        if not isinstance(anonymous, bool):
            raise RuntimeError("Hosted user has invalid anonymous status")
        user = _User(
            user_id=_item_string(item, "user_id"),
            auth_subject=_item_string(item, "auth_subject"),
            login_id=_item_string(item, "login_id"),
            role=_item_string(item, "role"),
            status=_item_string(item, "status"),
            is_anonymous=anonymous,
        )
        if user.status != "active":
            raise ApiProblem(403, "account_inactive", "このアカウントは利用できません。")
        if user.role != "user":
            raise RuntimeError(f"Unsupported hosted user role: {user.role!r}")
        return user

    def register(self, login_id: str, password: str) -> dict[str, Any]:
        user_id = uuid.uuid4().hex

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
            self._transact_put_new([self._auth_item(user), self._user_item(user)])
        except Exception as original_exc:
            try:
                self._cognito.admin_delete_user(
                    UserPoolId=self._user_pool_id,
                    Username=login_id,
                )
            except Exception as cleanup_exc:
                raise RuntimeError(
                    "Hosted registration failed after Cognito user creation, "
                    "and cleanup of the Cognito user also failed."
                ) from cleanup_exc
            raise original_exc

        return {
            "user_id": user.user_id,
            "login_id": user.login_id,
            "role": user.role,
            "status": user.status,
        }

    def create_group(self, auth_subject: str, name: str) -> dict[str, Any]:
        owner = self._user_by_auth_subject(auth_subject)
        require_registered(owner)
        self._require_role(owner, "user")

        memberships = self._membership_items_for_user(owner.user_id)
        if len(memberships) >= MAX_GROUPS_PER_USER:
            raise ApiProblem(
                409,
                "group_limit_reached",
                f"1アカウントが参加できるグループは最大{MAX_GROUPS_PER_USER}個です。",
            )

        group_id = uuid.uuid4().hex
        group_code = _new_invite_code()
        code_hash = _invite_hash(group_code)
        group_item = {
            "pk": _string_attr(f"GROUP#{group_id}"),
            "sk": _string_attr("META"),
            "entity": _string_attr("group"),
            "group_id": _string_attr(group_id),
            "name": _string_attr(name),
            "created_by": _string_attr(owner.user_id),
            "visibility": _string_attr("private"),
            "group_code": _string_attr(group_code),
            "invite_hash": _string_attr(code_hash),
            "invite_status": _string_attr("active"),
            "invite_expires_at_epoch": _number_attr(PERMANENT_GROUP_ID_EXPIRES_AT_EPOCH),
        }
        invite_item = {
            "pk": _string_attr(f"INVITE#{code_hash}"),
            "sk": _string_attr("META"),
            "entity": _string_attr("group_invite"),
            "code_hash": _string_attr(code_hash),
            "group_id": _string_attr(group_id),
            "group_name": _string_attr(name),
            "created_by": _string_attr(owner.user_id),
            "status": _string_attr("active"),
            "expires_at_epoch": _number_attr(PERMANENT_GROUP_ID_EXPIRES_AT_EPOCH),
        }
        group_member_item = self._membership_item(
            pk=f"GROUP#{group_id}",
            sk=f"MEMBER#{owner.user_id}",
            user=owner,
            group_id=group_id,
            group_name=name,
            role="owner",
        )
        user_membership_item = self._membership_item(
            pk=f"USER#{owner.user_id}",
            sk=f"GROUP#{group_id}",
            user=owner,
            group_id=group_id,
            group_name=name,
            role="owner",
        )
        self._transact_put_new(
            [group_item, invite_item, group_member_item, user_membership_item]
        )

        return {
            "group_id": group_id,
            "name": name,
            "role": "owner",
            "status": "active",
            "visibility": "private",
        }

    def list_members(self, auth_subject: str, group_id: str) -> list[dict[str, str]]:
        user = self._user_by_auth_subject(auth_subject)
        if group_id == HOSTED_COMMUNITY_GROUP_ID:
            raise ApiProblem(
                400,
                "community_has_no_member_list",
                "みんなの広場にはメンバー一覧がありません。",
            )
        self._require_active_membership(user.user_id, group_id)
        members = []
        for item in self._membership_items_for_group(group_id):
            if _item_string(item, "status") != "active":
                continue
            members.append(
                {
                    "user_id": _item_string(item, "user_id"),
                    "login_id": _item_string(item, "login_id"),
                    "role": _item_string(item, "role"),
                    "status": "active",
                }
            )
        members.sort(key=lambda member: (member["role"], member["login_id"]))
        return members

    def create_invite(self, auth_subject: str, group_id: str) -> dict[str, Any]:
        user = self._user_by_auth_subject(auth_subject)
        require_registered(user)
        if group_id == HOSTED_COMMUNITY_GROUP_ID:
            raise ApiProblem(
                400,
                "community_has_no_invite",
                "みんなの広場には招待コードがありません。",
            )
        self._require_active_membership(user.user_id, group_id)
        group_item = self._get_item(pk=f"GROUP#{group_id}", sk="META")
        if group_item is None:
            raise RuntimeError(f"Membership points to missing group {group_id}")
        existing_code = _optional_item_string(group_item, "group_code")
        if existing_code is not None:
            return _permanent_group_id_payload(group_id, existing_code)

        # Existing groups created before permanent IDs are migrated exactly once.
        group_name = _item_string(group_item, "name")
        code = _new_invite_code()
        code_hash = _invite_hash(code)
        invite_item = {
            "pk": _string_attr(f"INVITE#{code_hash}"),
            "sk": _string_attr("META"),
            "entity": _string_attr("group_invite"),
            "code_hash": _string_attr(code_hash),
            "group_id": _string_attr(group_id),
            "group_name": _string_attr(group_name),
            "created_by": _string_attr(user.user_id),
            "status": _string_attr("active"),
            "expires_at_epoch": _number_attr(PERMANENT_GROUP_ID_EXPIRES_AT_EPOCH),
        }

        replacement_group = dict(group_item)
        replacement_group["group_code"] = _string_attr(code)
        replacement_group["invite_hash"] = _string_attr(code_hash)
        replacement_group["invite_status"] = _string_attr("active")
        replacement_group["invite_expires_at_epoch"] = _number_attr(
            PERMANENT_GROUP_ID_EXPIRES_AT_EPOCH
        )

        operations: list[dict[str, Any]] = [
            {
                "Put": {
                    "TableName": self._table_name,
                    "Item": invite_item,
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            },
            {
                "Put": {
                    "TableName": self._table_name,
                    "Item": replacement_group,
                    "ConditionExpression": "attribute_exists(pk)",
                }
            },
        ]
        previous_hash = _optional_item_string(group_item, "invite_hash")
        if previous_hash is not None and previous_hash != code_hash:
            operations.append(
                {
                    "Delete": {
                        "TableName": self._table_name,
                        "Key": {
                            "pk": _string_attr(f"INVITE#{previous_hash}"),
                            "sk": _string_attr("META"),
                        },
                    }
                }
            )
        self._dynamodb.transact_write_items(TransactItems=operations)
        return _permanent_group_id_payload(group_id, code)

    def revoke_invite(self, auth_subject: str, group_id: str) -> None:
        owner = self._user_by_auth_subject(auth_subject)
        self._require_owner_group(owner.user_id, group_id)
        raise ApiProblem(
            409,
            "group_id_is_permanent",
            "グループIDは固定のため、無効化や再発行はできません。",
        )

    def join_group(self, auth_subject: str, invite_code: str) -> dict[str, Any]:
        user = self._user_by_auth_subject(auth_subject)
        require_registered(user)
        self._require_role(user, "user")

        normalized = _normalize_invite_code(invite_code)
        code_hash = hashlib.sha256(normalized.encode("ascii")).hexdigest()
        invite_item = self._get_item(pk=f"INVITE#{code_hash}", sk="META")
        if invite_item is None:
            raise ApiProblem(404, "invite_not_found", "グループIDが見つかりません。")

        group_id = _item_string(invite_item, "group_id")
        group_item = self._get_item(pk=f"GROUP#{group_id}", sk="META")
        if group_item is None:
            raise RuntimeError(f"Group ID points to missing group {group_id}")
        group_code = _optional_item_string(group_item, "group_code")
        if (
            group_code is None
            or _normalize_invite_code(group_code) != normalized
            or _optional_item_string(group_item, "invite_hash") != code_hash
        ):
            raise ApiProblem(404, "invite_not_found", "グループIDが見つかりません。")

        if self._get_item(pk=f"USER#{user.user_id}", sk=f"GROUP#{group_id}") is not None:
            raise ApiProblem(409, "already_member", "すでにこのグループに参加しています。")

        user_memberships = self._membership_items_for_user(user.user_id)
        if len(user_memberships) >= MAX_GROUPS_PER_USER:
            raise ApiProblem(
                409,
                "group_limit_reached",
                f"1アカウントが参加できるグループは最大{MAX_GROUPS_PER_USER}個です。",
            )

        group_memberships = self._membership_items_for_group(group_id)
        active_members = [
            item for item in group_memberships if _item_string(item, "status") == "active"
        ]
        if len(active_members) >= MAX_MEMBERS_PER_GROUP:
            raise ApiProblem(
                409,
                "group_full",
                f"1グループに参加できる人数は最大{MAX_MEMBERS_PER_GROUP}人です。",
            )

        group_name = _item_string(group_item, "name")
        self._transact_put_new(
            [
                self._membership_item(
                    pk=f"USER#{user.user_id}",
                    sk=f"GROUP#{group_id}",
                    user=user,
                    group_id=group_id,
                    group_name=group_name,
                    role="member",
                ),
                self._membership_item(
                    pk=f"GROUP#{group_id}",
                    sk=f"MEMBER#{user.user_id}",
                    user=user,
                    group_id=group_id,
                    group_name=group_name,
                    role="member",
                ),
            ]
        )
        return {
            "group_id": group_id,
            "name": group_name,
            "role": "member",
            "status": "active",
        }

    def leave_group(self, auth_subject: str, group_id: str) -> None:
        user = self._user_by_auth_subject(auth_subject)
        if group_id == HOSTED_COMMUNITY_GROUP_ID:
            raise ApiProblem(
                400,
                "community_membership_is_implicit",
                "みんなの広場から脱退することはできません。",
            )
        membership = self._require_active_membership(user.user_id, group_id)
        role = _item_string(membership, "role")
        if role == "owner":
            raise ApiProblem(
                409,
                "owner_cannot_leave",
                "オーナーはグループをそのまま退出できません。",
            )
        if role != "member":
            raise RuntimeError(f"Unsupported hosted membership role: {role!r}")
        self._delete_membership(user.user_id, group_id)

    def remove_member(self, auth_subject: str, group_id: str, user_id: str) -> None:
        owner = self._user_by_auth_subject(auth_subject)
        self._require_owner_group(owner.user_id, group_id)
        target = self._get_item(pk=f"GROUP#{group_id}", sk=f"MEMBER#{user_id}")
        if target is None or _item_string(target, "status") != "active":
            raise ApiProblem(404, "member_not_found", "指定されたメンバーは存在しません。")
        if _item_string(target, "role") == "owner":
            raise ApiProblem(409, "owner_removal_not_supported", "オーナーは削除できません。")
        if _item_string(target, "role") != "member":
            raise RuntimeError("Unsupported hosted membership role")
        self._delete_membership(user_id, group_id)

    def _delete_membership(self, user_id: str, group_id: str) -> None:
        self._dynamodb.transact_write_items(
            TransactItems=[
                {
                    "Delete": {
                        "TableName": self._table_name,
                        "Key": {
                            "pk": _string_attr(f"GROUP#{group_id}"),
                            "sk": _string_attr(f"MEMBER#{user_id}"),
                        },
                        "ConditionExpression": "attribute_exists(pk)",
                    }
                },
                {
                    "Delete": {
                        "TableName": self._table_name,
                        "Key": {
                            "pk": _string_attr(f"USER#{user_id}"),
                            "sk": _string_attr(f"GROUP#{group_id}"),
                        },
                        "ConditionExpression": "attribute_exists(pk)",
                    }
                },
            ]
        )

    def _require_active_membership(self, user_id: str, group_id: str) -> dict[str, Any]:
        if group_id == HOSTED_COMMUNITY_GROUP_ID:
            if HOSTED_EDITION_ID == "girls":
                profile = self._get_item(pk=f"USER#{user_id}", sk="PROFILE")
                if profile is not None and "is_anonymous" in profile:
                    require_registered(self._user_from_item(profile))
            return self._community_membership(user_id)
        item = self._get_item(pk=f"GROUP#{group_id}", sk=f"MEMBER#{user_id}")
        if item is None or _item_string(item, "status") != "active":
            raise ApiProblem(403, "forbidden", "このグループのメンバーではありません。")
        role = _item_string(item, "role")
        if role not in {"owner", "member"}:
            raise RuntimeError(f"Unsupported hosted membership role: {role!r}")
        return item

    def _require_owner_group(self, user_id: str, group_id: str) -> dict[str, Any]:
        membership = self._require_active_membership(user_id, group_id)
        if _item_string(membership, "role") != "owner":
            raise ApiProblem(403, "forbidden", "このグループを管理する権限がありません。")
        group_item = self._get_item(pk=f"GROUP#{group_id}", sk="META")
        if group_item is None:
            raise RuntimeError(f"Membership points to missing group {group_id}")
        return group_item

    def _membership_items_for_group(self, group_id: str) -> list[dict[str, Any]]:
        response = self._dynamodb.query(
            TableName=self._table_name,
            KeyConditionExpression="pk = :pk AND begins_with(sk, :member_prefix)",
            ExpressionAttributeValues={
                ":pk": _string_attr(f"GROUP#{group_id}"),
                ":member_prefix": _string_attr("MEMBER#"),
            },
            ConsistentRead=True,
        )
        return self._query_items(response)
