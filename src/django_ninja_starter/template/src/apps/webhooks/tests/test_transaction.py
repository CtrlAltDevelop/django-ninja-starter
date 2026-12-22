"""Sending must not hold a lock or a transaction."""

from typing import Any
from unittest import mock

from django.db import connection

from apps.webhooks import services
from apps.webhooks.models import Delivery


def test_the_request_goes_out_outside_any_transaction(transactional_db: None) -> None:
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username="carol")
    services.create_endpoint(user, "https://hooks.example.test/in", ["a"])
    services.emit(user, "a", {})
    seen: list[tuple[bool, int]] = []

    def send(*args: Any, **kwargs: Any) -> Any:
        # A second worker arriving now finds nothing left to claim.
        seen.append((connection.in_atomic_block, services.deliver_due()))
        response = mock.MagicMock(status=200)
        response.__enter__.return_value = response
        return response

    with mock.patch.object(services._opener, "open", side_effect=send):
        assert services.deliver_due() == 1

    assert seen == [(False, 0)]


def test_an_endpoint_deleted_mid_send_is_not_an_error(transactional_db: None) -> None:
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username="dave")
    made = services.create_endpoint(user, "https://hooks.example.test/in", ["a"])
    services.emit(user, "a", {})

    def send(*args: Any, **kwargs: Any) -> Any:
        services.delete_endpoint(user, made["id"])
        raise OSError("gone")

    with mock.patch.object(services._opener, "open", side_effect=send):
        services.deliver_due()

    assert not Delivery.objects.exists()
