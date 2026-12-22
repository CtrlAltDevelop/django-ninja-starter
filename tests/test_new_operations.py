"""The newer operations answer over GraphQL and gRPC too, not only REST."""

from collections.abc import Callable
from typing import Any
from unittest import mock

import grpc
import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import Client

from apps.apikeys.grpc import apikeys_pb2, apikeys_pb2_grpc
from apps.files import services as files
from apps.files.grpc import files_pb2, files_pb2_grpc
from apps.files.tests.conftest import PNG, access_token, bearer
from apps.notifications.grpc import notifications_pb2, notifications_pb2_grpc
from apps.shop.grpc import shop_pb2, shop_pb2_grpc
from apps.wallet.grpc import wallet_pb2, wallet_pb2_grpc
from apps.webhooks import services as webhooks
from apps.webhooks.grpc import webhooks_pb2, webhooks_pb2_grpc


@pytest.fixture
def user(transactional_db: None, settings: Any) -> Any:
    settings.API_KEY_SCOPES = ["read"]
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    }
    return get_user_model().objects.create_user(username="u", email="u@example.test")


@pytest.fixture
def made(user: Any) -> dict[str, str]:
    from apps.apikeys.services import create_key

    with mock.patch.object(webhooks, "assert_public_target"):
        endpoint = webhooks.create_endpoint(user, "https://hooks.example.test/", ["a"])
    stored = files.upload(user, "a.png", ContentFile(PNG), len(PNG))
    key = create_key(user, "ci", ["read"])
    return {"endpoint": endpoint["id"], "file": stored["id"], "key": key["id"]}


def test_graphql(user: Any, made: dict[str, str]) -> None:
    queries = [
        f'mutation {{ updateWebhookEndpoint(endpointId: "{made["endpoint"]}", isActive: false)'
        " { isActive consecutiveFailures } }",
        f'mutation {{ rotateApiKey(keyId: "{made["key"]}", graceMinutes: 5) {{ key }} }}',
        f'mutation {{ createFileShare(fileId: "{made["file"]}") {{ token }} }}',
        f'mutation {{ revokeFileShares(fileId: "{made["file"]}") }}',
        'mutation { setMutedNotificationLevels(mutedLevels: ["info"]) }',
        "{ mutedNotificationLevels shopStockAlerts { product } shopReturns { id } }",
        '{ walletExportCsv(since: "2026-01-01", until: "2026-01-02") }',
    ]
    for query in queries:
        response = Client().post(
            "/graphql", {"query": query}, content_type="application/json", **bearer(user)
        )
        assert "errors" not in response.json(), (query, response.content)


def test_grpc(user: Any, made: dict[str, str], grpc_call: Callable[..., Any]) -> None:
    token = access_token(user)

    def call(stub: Any, method: str, request: Any) -> Any:
        return grpc_call(stub, method, request, token)

    hooks = webhooks_pb2_grpc.WebhookControllerStub
    paused = call(
        hooks,
        "Update",
        webhooks_pb2.UpdateRequest(endpoint_id=made["endpoint"], is_active=False),
    )
    assert not paused.is_active and list(paused.events) == ["a"]
    keys = apikeys_pb2_grpc.ApiKeyControllerStub
    assert call(keys, "Rotate", apikeys_pb2.RotateRequest(key_id=made["key"])).key
    store = files_pb2_grpc.FileControllerStub
    assert call(store, "Share", files_pb2.ShareRequest(file_id=made["file"])).token
    revoke = files_pb2.RevokeSharesRequest(file_id=made["file"])
    assert call(store, "RevokeShares", revoke).revoked == 1
    tray = notifications_pb2_grpc.NotificationControllerStub
    muted = notifications_pb2.SetPreferencesRequest(muted_levels=["info"])
    assert list(call(tray, "SetPreferences", muted).muted_levels) == ["info"]
    shop = shop_pb2_grpc.ShopAftersalesControllerStub
    assert not call(shop, "Alerts", shop_pb2.AlertsRequest()).alerts
    assert not call(shop, "Returns", shop_pb2.ReturnsRequest()).returns
    with pytest.raises(grpc.aio.AioRpcError) as refused:
        call(shop, "ReturnQueue", shop_pb2.ReturnQueueRequest())
    assert refused.value.code() is grpc.StatusCode.NOT_FOUND
    wallet = wallet_pb2_grpc.WalletControllerStub
    export = wallet_pb2.ExportCsvRequest(since="2026-01-01", until="2026-01-02")
    assert call(wallet, "ExportCsv", export).csv.startswith('"created_at"')
