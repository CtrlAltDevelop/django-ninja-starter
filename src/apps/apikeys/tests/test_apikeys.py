"""Keys are stored as hashes, shown once, and open only what names their scope."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from django.contrib import admin
from django.test import RequestFactory
from django.utils import timezone
from ninja.errors import HttpError

from apps.apikeys import services
from apps.apikeys.auth import ApiKeyAuth
from apps.apikeys.models import ApiKey
from apps.apikeys.tests.conftest import access_token
from infrastructure.common.errors import ApiError

BASE = "/api/v1/api-keys"


def make(user: Any, scopes: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    return services.create_key(user, "ci", scopes or ["reports:read"], **extra)


def present(key: str, scope: str = "reports:read") -> Any:
    request = RequestFactory().get("/", HTTP_X_API_KEY=key)
    return ApiKeyAuth(scope)(request), request


def test_only_the_hash_is_stored(alice: Any) -> None:
    made = make(alice)

    record = ApiKey.objects.get()

    assert made["key"].startswith("dnk_") and made["key"].startswith(record.prefix)
    stored = [str(getattr(record, field.attname)) for field in ApiKey._meta.fields]
    assert made["key"] not in stored
    assert "key" not in services.list_keys(alice)[0]


def test_a_key_opens_its_scope_and_names_its_owner(alice: Any) -> None:
    user, request = present(make(alice)["key"])

    assert user == alice and request.user == alice
    assert ApiKey.objects.get().last_used_at is not None


def test_a_key_is_refused_for_a_scope_it_lacks(alice: Any) -> None:
    with pytest.raises(HttpError) as refusal:
        present(make(alice)["key"], "reports:write")
    assert refusal.value.status_code == 403


def test_a_scope_the_deployment_dropped_stops_working(alice: Any, settings: Any) -> None:
    key = make(alice)["key"]
    settings.API_KEY_SCOPES = []

    with pytest.raises(HttpError):
        present(key)


@pytest.mark.parametrize("state", ["revoked", "expired", "inactive owner", "unknown", "missing"])
def test_a_dead_key_is_nobody(alice: Any, state: str) -> None:
    key = make(alice)["key"]
    if state == "revoked":
        services.revoke_key(alice, ApiKey.objects.get().pk)
    elif state == "expired":
        ApiKey.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    elif state == "inactive owner":
        type(alice).objects.filter(pk=alice.pk).update(is_active=False)
    elif state == "unknown":
        key += "x"
    else:
        key = ""

    assert present(key)[0] is None


@pytest.mark.parametrize(
    ("name", "scopes", "days"),
    [
        ("", ["reports:read"], 30),
        ("ci", [], 30),
        ("ci", ["admin"], 30),
        ("ci", ["reports:read"], 0),
        ("ci", ["reports:read"], 366),
    ],
)
def test_bad_requests_create_nothing(alice: Any, name: str, scopes: list[str], days: int) -> None:
    with pytest.raises(ApiError) as refusal:
        services.create_key(alice, name, scopes, expires_in_days=days)
    assert refusal.value.status == 400
    assert not ApiKey.objects.exists()


def test_no_scope_is_allowed_until_one_is_configured(alice: Any, settings: Any) -> None:
    settings.API_KEY_SCOPES = []

    with pytest.raises(ApiError):
        make(alice)


@pytest.mark.parametrize("key_id", ["nope", "00000000-0000-0000-0000-000000000000"])
def test_revoking_an_unknown_key_is_not_found(alice: Any, key_id: str) -> None:
    with pytest.raises(ApiError) as refusal:
        services.revoke_key(alice, key_id)
    assert refusal.value.status == 404


def test_nobody_sees_or_revokes_another_accounts_key(alice: Any, bob: Any) -> None:
    make(alice)

    assert services.list_keys(bob) == []
    with pytest.raises(ApiError):
        services.revoke_key(bob, ApiKey.objects.get().pk)
    assert ApiKey.objects.get().revoked_at is None


def test_rest_shows_the_key_once(alice: Any, client: Any) -> None:
    headers = {"HTTP_AUTHORIZATION": f"Bearer {access_token(alice)}"}

    made = client.post(
        BASE,
        {"name": "ci", "scopes": ["reports:read"]},
        content_type="application/json",
        **headers,
    )
    assert made.status_code == 201, made.content
    key = made.json()["data"]["key"]
    listed = client.get(BASE, **headers)
    assert key not in listed.content.decode()
    key_id = listed.json()["data"][0]["id"]
    assert client.delete(f"{BASE}/{key_id}", **headers).status_code == 204
    assert present(key)[0] is None


def test_a_key_cannot_manage_keys_or_the_account(alice: Any, client: Any) -> None:
    """Deny by default: an endpoint accepts a key only if it asks for one."""
    key = make(alice, ["reports:read", "reports:write"])["key"]

    for path in (BASE, "/api/v1/users/me"):
        assert client.get(path, HTTP_X_API_KEY=key).status_code == 401
        assert client.get(path, HTTP_AUTHORIZATION=f"Bearer {key}").status_code == 401


def test_changing_the_password_revokes_keys(alice: Any) -> None:
    from infrastructure.auth.core.sessions import revoke_all_for_user

    key = make(alice)["key"]
    revoke_all_for_user(alice)

    assert present(key)[0] is None


def test_keys_are_exported_without_hashes_and_erased(alice: Any) -> None:
    from infrastructure.accounts.erasure import erase
    from infrastructure.accounts.export import export

    key = make(alice)["key"]
    exported = str(export(alice)["api_keys"])
    assert "ci" in exported and ApiKey.objects.get().key_hash not in exported

    erase(alice)

    assert not ApiKey.objects.exists() and present(key)[0] is None


def test_staff_cannot_add_or_edit_keys_in_the_admin() -> None:
    model_admin = admin.site._registry[ApiKey]
    request = RequestFactory().get("/")

    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request)
    assert "key_hash" in (model_admin.exclude or ())


def test_graphql_round_trip(alice: Any, client: Any) -> None:
    headers = {"HTTP_AUTHORIZATION": f"Bearer {access_token(alice)}"}

    def ask(query: str) -> Any:
        return client.post(
            "/graphql", {"query": query}, content_type="application/json", **headers
        ).json()["data"]

    made = ask('mutation { createApiKey(name: "ci", scopes: ["reports:read"]) { id key } }')
    key, key_id = made["createApiKey"]["key"], made["createApiKey"]["id"]
    assert ask("{ apiKeys { id } }")["apiKeys"] == [{"id": key_id}]
    assert ask(f'mutation {chr(123)} revokeApiKey(keyId: "{key_id}") {chr(125)}') == {
        "revokeApiKey": True
    }
    assert present(key)[0] is None


def test_grpc_round_trip(transactional_db: None, alice: Any, grpc_call: Callable[..., Any]) -> None:
    from google.protobuf.empty_pb2 import Empty

    from apps.apikeys.grpc import apikeys_pb2, apikeys_pb2_grpc

    stub = apikeys_pb2_grpc.ApiKeyControllerStub
    token = access_token(alice)

    made = grpc_call(
        stub, "Create", apikeys_pb2.CreateRequest(name="ci", scopes=["reports:read"]), token
    )
    listed = grpc_call(stub, "List", Empty(), token)
    revoked = grpc_call(stub, "Revoke", apikeys_pb2.RevokeRequest(key_id=made.api_key.id), token)

    assert made.key.startswith("dnk_")
    assert [row.id for row in listed.keys] == [made.api_key.id]
    assert revoked.revoked and present(made.key)[0] is None
