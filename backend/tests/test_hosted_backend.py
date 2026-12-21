from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

BACKEND_SRC = Path(__file__).resolve().parents[1] / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from errors import ApiProblem  # noqa: E402
from hosted_backend import (  # noqa: E402
    HOSTED_COMMUNITY_GROUP_ID,
    HOSTED_COMMUNITY_GROUP_NAME,
    HostedAwsBackend,
)


class FakeAwsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeCognito:
    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        self.counter = 0

    def admin_create_user(
        self,
        *,
        UserPoolId: str,
        Username: str,
        TemporaryPassword: str,
        MessageAction: str,
    ) -> dict[str, Any]:
        del UserPoolId
        if MessageAction != "SUPPRESS":
            raise AssertionError(MessageAction)
        if Username in self.users:
            raise FakeAwsError("UsernameExistsException")
        self.counter += 1
        self.users[Username] = {
            "sub": f"hosted-sub-{self.counter}",
            "password": TemporaryPassword,
            "temporary": True,
        }
        return {}

    def admin_set_user_password(
        self,
        *,
        UserPoolId: str,
        Username: str,
        Password: str,
        Permanent: bool,
    ) -> None:
        del UserPoolId
        user = self.users.get(Username)
        if user is None:
            raise FakeAwsError("UserNotFoundException")
        user["password"] = Password
        user["temporary"] = not Permanent

    def admin_get_user(self, *, UserPoolId: str, Username: str) -> dict[str, Any]:
        del UserPoolId
        user = self.users.get(Username)
        if user is None:
            raise FakeAwsError("UserNotFoundException")
        attributes = [{"Name": "sub", "Value": user["sub"]}]
        if "email" in user:
            attributes.extend(
                [
                    {"Name": "email", "Value": user["email"]},
                    {
                        "Name": "email_verified",
                        "Value": "true" if user.get("email_verified") else "false",
                    },
                ]
            )
        return {
            "Username": Username,
            "UserAttributes": attributes,
        }

    def update_user_attributes(
        self, *, AccessToken: str, UserAttributes: list[dict[str, str]]
    ) -> dict[str, Any]:
        user = self._user_for_access_token(AccessToken)
        if UserAttributes != [{"Name": "email", "Value": UserAttributes[0]["Value"]}]:
            raise AssertionError(UserAttributes)
        email = UserAttributes[0]["Value"]
        user["pending_email"] = email
        user["verification_code"] = "123456"
        return {
            "CodeDeliveryDetailsList": [
                {
                    "AttributeName": "email",
                    "DeliveryMedium": "EMAIL",
                    "Destination": "a***@example.com",
                }
            ]
        }

    def verify_user_attribute(
        self, *, AccessToken: str, AttributeName: str, Code: str
    ) -> dict[str, Any]:
        if AttributeName != "email":
            raise AssertionError(AttributeName)
        user = self._user_for_access_token(AccessToken)
        if user.get("verification_code") != Code:
            raise FakeAwsError("CodeMismatchException")
        user["email"] = user.pop("pending_email")
        user["email_verified"] = True
        user.pop("verification_code", None)
        return {}

    def _user_for_access_token(self, access_token: str) -> dict[str, Any]:
        if not access_token.startswith("access-"):
            raise FakeAwsError("NotAuthorizedException")
        user = self.users.get(access_token.removeprefix("access-"))
        if user is None:
            raise FakeAwsError("NotAuthorizedException")
        return user

    def admin_delete_user(self, *, UserPoolId: str, Username: str) -> None:
        del UserPoolId
        if Username not in self.users:
            raise FakeAwsError("UserNotFoundException")
        del self.users[Username]

    def initiate_auth(
        self,
        *,
        ClientId: str,
        AuthFlow: str,
        AuthParameters: dict[str, str],
    ) -> dict[str, Any]:
        del ClientId
        if AuthFlow != "USER_PASSWORD_AUTH":
            raise AssertionError(AuthFlow)
        username = AuthParameters["USERNAME"]
        password = AuthParameters["PASSWORD"]
        user = self.users.get(username)
        if user is None or user["password"] != password:
            raise FakeAwsError("NotAuthorizedException")
        if user["temporary"]:
            raise AssertionError("Hosted users must have permanent passwords")
        return {
            "AuthenticationResult": {
                "AccessToken": f"access-{username}",
                "RefreshToken": f"refresh-{username}",
                "TokenType": "Bearer",
                "ExpiresIn": 3600,
            }
        }


class FakeDynamoDb:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    @staticmethod
    def _s(attribute: dict[str, str]) -> str:
        return attribute["S"]

    def get_item(
        self,
        *,
        TableName: str,
        Key: dict[str, dict[str, str]],
        ConsistentRead: bool,
    ) -> dict[str, Any]:
        del TableName, ConsistentRead
        key = (self._s(Key["pk"]), self._s(Key["sk"]))
        item = self.items.get(key)
        return {} if item is None else {"Item": item}

    def query(
        self,
        *,
        TableName: str,
        KeyConditionExpression: str,
        ExpressionAttributeValues: dict[str, dict[str, str]],
        ConsistentRead: bool,
    ) -> dict[str, Any]:
        del TableName, ConsistentRead
        if "begins_with" not in KeyConditionExpression:
            raise AssertionError(KeyConditionExpression)
        pk = self._s(ExpressionAttributeValues[":pk"])
        prefix_keys = [key for key in ExpressionAttributeValues if key != ":pk"]
        if len(prefix_keys) != 1:
            raise AssertionError(ExpressionAttributeValues)
        prefix = self._s(ExpressionAttributeValues[prefix_keys[0]])
        return {
            "Items": [
                item
                for (item_pk, item_sk), item in self.items.items()
                if item_pk == pk and item_sk.startswith(prefix)
            ]
        }

    def transact_write_items(self, *, TransactItems: list[dict[str, Any]]) -> None:
        for operation in TransactItems:
            if "Put" in operation:
                request = operation["Put"]
                item = request["Item"]
                key = (self._s(item["pk"]), self._s(item["sk"]))
                condition = request.get("ConditionExpression")
                if condition == "attribute_not_exists(pk)" and key in self.items:
                    raise FakeAwsError("TransactionCanceledException")
                if condition == "attribute_exists(pk)" and key not in self.items:
                    raise FakeAwsError("TransactionCanceledException")
            elif "Delete" in operation:
                request = operation["Delete"]
                key = (self._s(request["Key"]["pk"]), self._s(request["Key"]["sk"]))
                if request.get("ConditionExpression") == "attribute_exists(pk)" and key not in self.items:
                    raise FakeAwsError("TransactionCanceledException")
            elif "Update" in operation:
                request = operation["Update"]
                key = (self._s(request["Key"]["pk"]), self._s(request["Key"]["sk"]))
                item = self.items.get(key)
                if item is None:
                    raise FakeAwsError("TransactionCanceledException")
                condition = request.get("ConditionExpression", "")
                values = request.get("ExpressionAttributeValues", {})
                if "attribute_not_exists(deletion_state)" in condition and "deletion_state" in item:
                    raise FakeAwsError("TransactionCanceledException")
                if "source_revision = :expected_revision" in condition and (
                    item.get("source_revision") != values[":expected_revision"]
                ):
                    raise FakeAwsError("TransactionCanceledException")
                if "editable = :editable" in condition and item.get("editable") != values[":editable"]:
                    raise FakeAwsError("TransactionCanceledException")
                if "attribute_not_exists(published_version)" in condition and "published_version" in item:
                    raise FakeAwsError("TransactionCanceledException")
                if "published_version = :previous_version" in condition and (
                    item.get("published_version") != values[":previous_version"]
                ):
                    raise FakeAwsError("TransactionCanceledException")
                for name, value in (
                    ("auth_subject", ":old_subject"),
                    ("is_anonymous", ":anonymous"),
                    ("#status", ":active"),
                ):
                    if f"{name} = {value}" in condition:
                        field = request.get("ExpressionAttributeNames", {}).get(name, name)
                        if item.get(field) != values[value]:
                            raise FakeAwsError("TransactionCanceledException")
            else:
                raise AssertionError(operation)

        for operation in TransactItems:
            if "Put" in operation:
                item = operation["Put"]["Item"]
                key = (self._s(item["pk"]), self._s(item["sk"]))
                self.items[key] = item
            elif "Delete" in operation:
                request = operation["Delete"]
                key = (self._s(request["Key"]["pk"]), self._s(request["Key"]["sk"]))
                self.items.pop(key, None)
            else:
                request = operation["Update"]
                key = (self._s(request["Key"]["pk"]), self._s(request["Key"]["sk"]))
                replacement = dict(self.items[key])
                expression = request["UpdateExpression"]
                values = request["ExpressionAttributeValues"]
                set_part, separator, remove_part = expression.partition(" REMOVE ")
                if not set_part.startswith("SET "):
                    raise AssertionError(f"Unsupported fake UpdateExpression: {expression}")
                assignments = set_part.removeprefix("SET ").split(", ")
                for assignment in assignments:
                    field, value_name = assignment.split(" = ", 1)
                    field = request.get("ExpressionAttributeNames", {}).get(field, field)
                    replacement[field] = values[value_name]
                if separator:
                    for field in remove_part.split(", "):
                        replacement.pop(field, None)
                self.items[key] = replacement


class HostedBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cognito = FakeCognito()
        self.dynamo = FakeDynamoDb()
        self.backend = HostedAwsBackend(
            cognito=self.cognito,
            dynamodb=self.dynamo,
            user_pool_id="pool",
            app_client_id="client",
            table_name="table",
        )

    def _register(self, login_id: str) -> str:
        self.backend.register(login_id, "secret12")
        return self.cognito.users[login_id]["sub"]

    def _community(self) -> dict[str, str]:
        return {
            "group_id": HOSTED_COMMUNITY_GROUP_ID,
            "name": HOSTED_COMMUNITY_GROUP_NAME,
            "role": "member",
            "status": "active",
        }

    def test_register_creates_permanent_hosted_user(self) -> None:
        subject = self._register("alice")
        self.assertFalse(self.cognito.users["alice"]["temporary"])
        me = self.backend.me(subject)
        self.assertEqual(me["user"]["login_id"], "alice")
        self.assertEqual(me["user"]["role"], "user")
        self.assertEqual(me["groups"], [self._community()])
        logged_in = self.backend.login("alice", "secret12")
        self.assertEqual(logged_in["state"], "authenticated")

    def test_community_membership_is_implicit_and_cannot_be_managed(self) -> None:
        alice = self._register("alice")

        self.assertEqual(self.backend.list_groups(alice), [self._community()])
        self.assertFalse(
            any(
                HOSTED_COMMUNITY_GROUP_ID in key_part
                for key in self.dynamo.items
                for key_part in key
            )
        )

        operations = (
            ("community_has_no_member_list", self.backend.list_members),
            ("community_has_no_invite", self.backend.create_invite),
            ("community_membership_is_implicit", self.backend.leave_group),
        )
        for expected_error, operation in operations:
            with self.subTest(operation=operation.__name__):
                with self.assertRaises(ApiProblem) as caught:
                    operation(alice, HOSTED_COMMUNITY_GROUP_ID)
                self.assertEqual(caught.exception.status_code, 400)
                self.assertEqual(caught.exception.error, expected_error)

    def test_duplicate_login_id_is_rejected(self) -> None:
        self._register("alice")
        with self.assertRaises(ApiProblem) as caught:
            self.backend.register("alice", "secret34")
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.error, "login_id_conflict")

    def test_owner_can_invite_member_and_member_can_leave(self) -> None:
        alice = self._register("alice")
        bob = self._register("bob")
        group = self.backend.create_group(alice, "月影荘")
        invite = self.backend.create_invite(alice, group["group_id"])

        joined = self.backend.join_group(bob, invite["code"])
        self.assertEqual(joined["role"], "member")
        self.assertEqual(joined["name"], "月影荘")
        members = self.backend.list_members(alice, group["group_id"])
        self.assertEqual({member["role"] for member in members}, {"owner", "member"})

        self.backend.leave_group(bob, group["group_id"])
        self.assertEqual(
            self.backend.list_groups(bob),
            [self._community()],
        )

    def test_group_id_is_stable_across_reads(self) -> None:
        alice = self._register("alice")
        bob = self._register("bob")
        group = self.backend.create_group(alice, "秘密基地")
        first = self.backend.create_invite(alice, group["group_id"])
        second = self.backend.create_invite(alice, group["group_id"])

        self.assertEqual(first["code"], second["code"])
        joined = self.backend.join_group(bob, first["code"])
        self.assertEqual(joined["group_id"], group["group_id"])

    def test_group_member_can_read_same_permanent_group_id(self) -> None:
        alice = self._register("alice")
        bob = self._register("bob")
        group = self.backend.create_group(alice, "みんなのアトリエ")
        owner_view = self.backend.create_invite(alice, group["group_id"])
        self.backend.join_group(bob, owner_view["code"])

        member_view = self.backend.create_invite(bob, group["group_id"])

        self.assertEqual(member_view["code"], owner_view["code"])
        self.assertEqual(member_view["group_id"], group["group_id"])

    def test_group_id_cannot_be_revoked(self) -> None:
        alice = self._register("alice")
        bob = self._register("bob")
        group = self.backend.create_group(alice, "創作部屋")
        invite = self.backend.create_invite(alice, group["group_id"])

        with self.assertRaises(ApiProblem) as caught:
            self.backend.revoke_invite(alice, group["group_id"])
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.error, "group_id_is_permanent")

        joined = self.backend.join_group(bob, invite["code"])
        self.assertEqual(joined["group_id"], group["group_id"])

    def test_owner_cannot_leave_group(self) -> None:
        alice = self._register("alice")
        group = self.backend.create_group(alice, "小説部屋")
        with self.assertRaises(ApiProblem) as caught:
            self.backend.leave_group(alice, group["group_id"])
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.error, "owner_cannot_leave")

    def test_owner_can_remove_member_but_not_owner(self) -> None:
        alice = self._register("alice")
        bob = self._register("bob")
        group = self.backend.create_group(alice, "設定資料室")
        invite = self.backend.create_invite(alice, group["group_id"])
        self.backend.join_group(bob, invite["code"])

        bob_id = self.backend.me(bob)["user"]["user_id"]
        self.backend.remove_member(alice, group["group_id"], bob_id)
        self.assertEqual(self.backend.list_groups(bob), [self._community()])

        alice_id = self.backend.me(alice)["user"]["user_id"]
        with self.assertRaises(ApiProblem) as caught:
            self.backend.remove_member(alice, group["group_id"], alice_id)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.error, "owner_removal_not_supported")


if __name__ == "__main__":
    unittest.main()
