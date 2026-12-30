"""Whose address is recorded, and whose is trusted."""

from typing import Any

import pytest
from django.test import RequestFactory

from infrastructure.common.client_ip import client_ip, trusted_ip


def request(forwarded: str = "", remote: str = "10.0.0.1") -> Any:
    extra = {"HTTP_X_FORWARDED_FOR": forwarded} if forwarded else {}
    return RequestFactory().get("/", REMOTE_ADDR=remote, **extra)


def test_undeclared_proxies_are_recorded_but_never_trusted(settings: Any) -> None:
    settings.TRUSTED_PROXY_COUNT = None

    assert client_ip(request("203.0.113.7, 70.41.3.18")) == "203.0.113.7"
    assert trusted_ip(request("203.0.113.7")) == "10.0.0.1"


@pytest.mark.parametrize(
    ("count", "expected"),
    [(0, "10.0.0.1"), (1, "70.41.3.18"), (2, "203.0.113.7"), (9, "1.1.1.1")],
)
def test_the_entry_is_counted_from_the_right(settings: Any, count: int, expected: str) -> None:
    settings.TRUSTED_PROXY_COUNT = count
    asked = request("1.1.1.1, 203.0.113.7, 70.41.3.18")

    assert client_ip(asked) == trusted_ip(asked) == expected


@pytest.mark.parametrize("junk", ["unknown", "203.0.113.7:4711", "<script>", "1.2.3"])
def test_what_is_not_an_address_never_reaches_the_database(settings: Any, junk: str) -> None:
    """PostgreSQL refuses it in an `inet` column, which made a sign-in answer 500."""
    settings.TRUSTED_PROXY_COUNT = None
    assert client_ip(request(junk)) == "10.0.0.1"
    settings.TRUSTED_PROXY_COUNT = 1
    assert client_ip(request(junk)) == "10.0.0.1"
    assert client_ip(request(junk, remote="")) is None
