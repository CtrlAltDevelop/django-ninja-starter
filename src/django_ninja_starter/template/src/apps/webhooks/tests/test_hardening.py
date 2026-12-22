"""Pinned addresses, hostile receivers and malformed input."""

import http.client
import socket
from typing import Any
from unittest import mock

import pytest

from apps.webhooks import services
from apps.webhooks.models import DeliveryStatus
from apps.webhooks.tests.conftest import PUBLIC_IP
from infrastructure.common.errors import ApiError

URL = "https://hooks.example.test/in"


def _queued(user: Any) -> Any:
    services.create_endpoint(user, URL, ["order.paid"])
    (delivery,) = services.emit(user, "order.paid", {"order": 1})
    return delivery


@pytest.mark.parametrize("error", [http.client.BadStatusLine("junk"), http.client.LineTooLong("x")])
def test_a_malformed_response_is_a_failed_attempt(alice: Any, error: Exception) -> None:
    delivery = _queued(alice)
    with mock.patch.object(services._opener, "open", side_effect=error):
        assert services.deliver_due() == 1

    delivery.refresh_from_db()
    assert delivery.status == DeliveryStatus.PENDING
    assert delivery.attempt_log.get().status_code is None


def test_the_connection_goes_to_the_address_that_was_checked(alice: Any) -> None:
    """A rebinding resolver answers public once and private afterwards."""
    delivery = _queued(alice)
    answers = iter([PUBLIC_IP])
    dialled: list[str] = []

    def resolve(host: str, port: int, *args: Any, **kwargs: Any) -> list[Any]:
        address = next(answers, "127.0.0.1")
        return [(2, 1, 6, "", (address, port))]

    def dial(address: tuple[str, int], *args: Any, **kwargs: Any) -> Any:
        dialled.append(address[0])
        raise ConnectionRefusedError("stop here")

    with (
        mock.patch.object(socket, "getaddrinfo", resolve),
        mock.patch.object(socket, "create_connection", dial),
    ):
        services.deliver_due()

    assert dialled == [PUBLIC_IP]
    assert "stop here" in delivery.attempt_log.get().error


@pytest.mark.parametrize("address", ["64:ff9b::a9fe:a9fe", "2002:7f00:1::", "::ffff:127.0.0.1"])
def test_ipv6_forms_of_private_ipv4_are_refused(address: str) -> None:
    assert not services._is_public(address)


@pytest.mark.parametrize(
    "url",
    [
        "https://hooks.example.test:99999/in",
        "https://hooks.example.test:abc/in",
        "https://[::1/in",
        "https://[nonsense]/in",
        "https://user:secret@hooks.example.test/in",
        "https://hooks.example.test/a b",
        "https://hooks.example.test/" + "a" * 2000,
    ],
)
def test_a_malformed_or_overlong_url_is_a_refusal(alice: Any, url: str) -> None:
    with pytest.raises(ApiError) as refused:
        services.create_endpoint(alice, url, ["order.paid"])

    assert refused.value.status == 400
