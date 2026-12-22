"""Changing, pausing and auto-disabling endpoints."""

from typing import Any
from unittest import mock

import pytest
from django.test import Client

from apps.webhooks import services
from apps.webhooks.models import Delivery, Endpoint
from apps.webhooks.tests.conftest import access_token, resolving_to
from infrastructure.common.errors import ApiError

URL = "https://hooks.example.test/in"


def test_only_the_given_fields_change(alice: Any) -> None:
    made = services.create_endpoint(alice, URL, ["a"])

    changed = services.update_endpoint(alice, made["id"], events=["b"])

    assert (changed["url"], changed["events"], changed["secret"]) == (URL, ["b"], "")


def test_an_update_is_validated_and_owned(alice: Any, bob: Any) -> None:
    made = services.create_endpoint(alice, URL, ["a"])

    with resolving_to("127.0.0.1"), pytest.raises(ApiError):
        services.update_endpoint(alice, made["id"], url=URL)
    with pytest.raises(ApiError) as refused:
        services.update_endpoint(bob, made["id"], is_active=False)
    assert refused.value.status == 404
    with pytest.raises(ApiError):
        services.update_endpoint(alice, made["id"])


def test_a_paused_endpoint_keeps_its_queue_until_resumed(alice: Any) -> None:
    made = services.create_endpoint(alice, URL, ["a"])
    services.emit(alice, "a", {})
    services.update_endpoint(alice, made["id"], is_active=False)

    with mock.patch.object(services._opener, "open", side_effect=OSError("down")) as sent:
        assert services.deliver_due() == 0
        services.update_endpoint(alice, made["id"], is_active=True)
        assert services.deliver_due() == 1

    assert sent.call_count == 1


def test_repeated_failures_switch_the_endpoint_off(alice: Any, settings: Any) -> None:
    settings.WEBHOOKS_DISABLE_AFTER_FAILURES = 2
    made = services.create_endpoint(alice, URL, ["a"])
    for _ in range(3):
        services.emit(alice, "a", {})

    with mock.patch.object(services._opener, "open", side_effect=OSError("down")):
        assert services.deliver_due() == 2

    endpoint = Endpoint.objects.get(id=made["id"])
    assert (endpoint.is_active, endpoint.consecutive_failures) == (False, 2)
    assert Delivery.objects.filter(attempts=0).count() == 1
    resumed = services.update_endpoint(alice, made["id"], is_active=True)
    assert resumed["consecutive_failures"] == 0


def test_patch_over_rest(alice: Any) -> None:
    made = services.create_endpoint(alice, URL, ["a"])

    response = Client().patch(
        f"/api/v1/webhooks/{made['id']}",
        {"is_active": False},
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {access_token(alice)}",
    )

    assert response.status_code == 200, response.content
    assert response.json()["data"]["is_active"] is False
