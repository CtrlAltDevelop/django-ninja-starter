"""Test pings and redelivery: the owner's endpoints only, sent by the delivery command."""

from collections.abc import Callable
from typing import Any

import grpc
import pytest

from apps.webhooks import services
from apps.webhooks.models import Delivery, DeliveryStatus
from apps.webhooks.tests.conftest import access_token, resolving_to
from infrastructure.common.errors import ApiError

URL = "https://hooks.example.test/in"
BASE = "/api/v1/webhooks"


def make_endpoint(user: Any) -> str:
    return str(services.create_endpoint(user, URL, ["order.paid"])["id"])


def finished(user: Any, status: Any = DeliveryStatus.FAILED) -> Delivery:
    delivery = services.emit(user, "order.paid", {"n": 1})[0]
    Delivery.objects.filter(pk=delivery.pk).update(status=status, next_attempt_at=None)
    return delivery


def test_ping_queues_without_sending(alice: Any) -> None:
    endpoint = make_endpoint(alice)

    row = services.ping(alice, endpoint)

    assert (row["event"], row["status"], row["attempts"]) == ("ping", "pending", 0)


def test_redeliver_queues_the_same_delivery_again(alice: Any) -> None:
    endpoint = make_endpoint(alice)
    delivery = finished(alice)

    row = services.redeliver(alice, endpoint, str(delivery.pk))

    assert row["id"] == str(delivery.pk)
    assert row["status"] == "pending" and row["next_attempt_at"]
    assert Delivery.objects.count() == 1


def test_a_redelivery_is_still_guarded_against_private_targets(alice: Any) -> None:
    endpoint = make_endpoint(alice)
    services.redeliver(alice, endpoint, str(finished(alice).pk))

    with resolving_to("169.254.169.254"):
        services.deliver_due()

    [attempt] = Delivery.objects.get().attempt_log.all()
    assert attempt.status_code is None and "private" in attempt.error


@pytest.mark.parametrize("delivery_id", ["nope", "00000000-0000-0000-0000-000000000000"])
def test_an_unknown_delivery_is_not_found(alice: Any, delivery_id: str) -> None:
    with pytest.raises(ApiError) as refusal:
        services.redeliver(alice, make_endpoint(alice), delivery_id)
    assert refusal.value.status == 404


def test_somebody_elses_endpoint_and_delivery_are_not_found(alice: Any, bob: Any) -> None:
    endpoint = make_endpoint(alice)
    theirs = finished(alice)
    mine = make_endpoint(bob)

    for call in (
        lambda: services.ping(bob, endpoint),
        lambda: services.redeliver(bob, endpoint, str(theirs.pk)),
        lambda: services.redeliver(bob, mine, str(theirs.pk)),
    ):
        with pytest.raises(ApiError) as refusal:
            call()
        assert refusal.value.status == 404


def test_pending_deliveries_and_inactive_endpoints_are_refused(alice: Any) -> None:
    endpoint = make_endpoint(alice)
    pending = services.emit(alice, "order.paid", {})[0]
    with pytest.raises(ApiError, match="already") as refusal:
        services.redeliver(alice, endpoint, str(pending.pk))
    assert refusal.value.status == 409

    pending.endpoint.__class__.objects.update(is_active=False)
    with pytest.raises(ApiError, match="inactive"):
        services.ping(alice, endpoint)


def test_rest_ping_and_redeliver(alice: Any, client: Any) -> None:
    endpoint = make_endpoint(alice)
    headers = {"HTTP_AUTHORIZATION": f"Bearer {access_token(alice)}"}
    delivery = finished(alice, DeliveryStatus.SUCCEEDED)

    pinged = client.post(f"{BASE}/{endpoint}/ping", **headers)
    again = client.post(f"{BASE}/{endpoint}/deliveries/{delivery.pk}/redeliver", **headers)

    assert pinged.status_code == 202, pinged.content
    assert again.status_code == 202, again.content
    assert client.post(f"{BASE}/{endpoint}/ping").status_code == 401


def test_graphql_ping_and_redeliver(alice: Any, client: Any) -> None:
    endpoint = make_endpoint(alice)
    delivery = finished(alice)
    query = """
    mutation ($endpoint: String!, $delivery: String!) {
      pingWebhookEndpoint(endpointId: $endpoint) { event }
      redeliverWebhook(endpointId: $endpoint, deliveryId: $delivery) { status }
    }
    """

    body = client.post(
        "/graphql",
        {"query": query, "variables": {"endpoint": endpoint, "delivery": str(delivery.pk)}},
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {access_token(alice)}",
    ).json()

    assert body["data"]["pingWebhookEndpoint"] == {"event": "ping"}
    assert body["data"]["redeliverWebhook"] == {"status": "pending"}


def test_grpc_ping_and_redeliver(
    transactional_db: None, alice: Any, grpc_call: Callable[..., Any]
) -> None:
    from apps.webhooks.grpc import webhooks_pb2, webhooks_pb2_grpc

    stub = webhooks_pb2_grpc.WebhookControllerStub
    endpoint = make_endpoint(alice)
    token = access_token(alice)
    delivery = finished(alice)

    pinged = grpc_call(stub, "Ping", webhooks_pb2.PingRequest(endpoint_id=endpoint), token)
    again = grpc_call(
        stub,
        "Redeliver",
        webhooks_pb2.RedeliverRequest(endpoint_id=endpoint, delivery_id=str(delivery.pk)),
        token,
    )

    assert (pinged.event, again.id) == ("ping", str(delivery.pk))


def test_manual_sends_are_capped_per_account(
    alice: Any, bob: Any, client: Any, settings: Any
) -> None:
    settings.WEBHOOKS_MANUAL_SENDS_PER_HOUR = 2
    endpoint, theirs = make_endpoint(alice), make_endpoint(bob)
    delivery = finished(alice)
    services.ping(alice, endpoint)
    services.redeliver(alice, endpoint, str(delivery.pk))
    queued = Delivery.objects.count()

    rest = client.post(
        f"{BASE}/{endpoint}/ping", HTTP_AUTHORIZATION=f"Bearer {access_token(alice)}"
    )
    graph = client.post(
        "/graphql",
        {
            "query": "mutation ($id: String!) { pingWebhookEndpoint(endpointId: $id) { event } }",
            "variables": {"id": endpoint},
        },
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {access_token(alice)}",
    ).json()

    assert rest.status_code == 429, rest.content
    assert graph["errors"][0]["extensions"]["status"] == 429
    assert Delivery.objects.count() == queued
    assert services.ping(bob, theirs)["event"] == "ping"


def test_grpc_manual_sends_are_capped(
    transactional_db: None, alice: Any, grpc_call: Callable[..., Any], settings: Any
) -> None:
    from apps.webhooks.grpc import webhooks_pb2, webhooks_pb2_grpc

    settings.WEBHOOKS_MANUAL_SENDS_PER_HOUR = 1
    endpoint = make_endpoint(alice)
    token = access_token(alice)
    request = webhooks_pb2.PingRequest(endpoint_id=endpoint)
    grpc_call(webhooks_pb2_grpc.WebhookControllerStub, "Ping", request, token)

    with pytest.raises(grpc.aio.AioRpcError) as refusal:
        grpc_call(webhooks_pb2_grpc.WebhookControllerStub, "Ping", request, token)

    assert refusal.value.code() == grpc.StatusCode.RESOURCE_EXHAUSTED
