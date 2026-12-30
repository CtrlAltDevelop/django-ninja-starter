"""Wildcards, filters, secret grace, Retry-After, bulk redelivery and the app events."""

import urllib.error
from datetime import timedelta
from email.message import Message
from typing import Any
from unittest import mock

import pytest
from django.apps import apps
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from apps.webhooks import services
from apps.webhooks.models import Delivery, DeliveryStatus, Endpoint
from apps.webhooks.tests.conftest import access_token
from infrastructure.common.errors import ApiError
from infrastructure.common.throttling import guard_rate, take_rate

URL = "https://hooks.example.test/in"


@pytest.mark.parametrize(
    ("pattern", "event", "wanted"),
    [
        ("*", "shop.order.paid", True),
        ("shop.*", "shop.order.paid", True),
        ("shop.order.*", "shop.order.paid", True),
        ("shop.order.*", "shop.orders.paid", False),
        ("shop.*", "shop", False),
        ("shop.order", "shop.order.paid", False),
    ],
)
def test_a_wildcard_covers_its_branch_only(pattern: str, event: str, wanted: bool) -> None:
    assert services.subscribed([pattern], event) is wanted


def test_a_wildcard_endpoint_is_sent_the_event(alice: Any) -> None:
    services.create_endpoint(alice, URL, ["shop.*"])

    assert len(services.emit(alice, "shop.order.paid", {})) == 1
    assert services.emit(alice, "wallet.entry.settled", {}) == []


@pytest.mark.parametrize("bad", ["shop*", "*.paid", "shop.*.paid", "**", "shop.paid\n"])
def test_a_misplaced_star_is_refused(alice: Any, bad: str) -> None:
    with mock.patch.object(services, "assert_public_target"), pytest.raises(ApiError):
        services.create_endpoint(alice, URL, [f"{bad}.x" if bad.endswith("\n") else bad])


def _make(user: Any, *statuses: str) -> Endpoint:
    made = Endpoint.objects.get(id=services.create_endpoint(user, URL, ["*"])["id"])
    for number, status in enumerate(statuses):
        Delivery.objects.create(endpoint=made, event=f"e.{number}", status=status)
    return made


def test_deliveries_filter_by_status_and_event(alice: Any) -> None:
    made = _make(alice, "failed", "succeeded", "failed")

    failed = services.list_deliveries(alice, made.id, status="failed")
    assert {row["event"] for row in failed} == {"e.0", "e.2"}
    assert len(services.list_deliveries(alice, made.id, event="e.1")) == 1
    with pytest.raises(ApiError):
        services.list_deliveries(alice, made.id, status="lost")


def test_both_secrets_sign_until_the_grace_period_ends(alice: Any) -> None:
    made = _make(alice)
    old = made.secret

    rotated = services.rotate_secret(alice, made.id, 10)

    made.refresh_from_db()
    header = services._signature(made, 1, b"{}")
    assert header.split(",")[1:] == [
        services.sign(rotated["secret"], 1, b"{}").split(",")[1],
        services.sign(old, 1, b"{}").split(",")[1],
    ]
    assert rotated["previous_secret_expires_at"]
    made.previous_secret_expires_at = timezone.now()
    assert services._signature(made, 1, b"{}") == services.sign(rotated["secret"], 1, b"{}")


def test_rotation_without_grace_drops_the_old_secret_at_once(alice: Any) -> None:
    made = _make(alice)
    services.rotate_secret(alice, made.id, 10)
    services.rotate_secret(alice, made.id)

    made.refresh_from_db()
    assert (made.previous_secret, made.previous_secret_expires_at) == ("", None)
    with pytest.raises(ApiError):
        services.rotate_secret(alice, made.id, services.MAX_GRACE_MINUTES + 1)


def _refusal(status: int, retry_after: str) -> urllib.error.HTTPError:
    headers = Message()
    headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(URL, status, "busy", headers, None)


@pytest.mark.parametrize(
    ("status", "asked", "seconds"),
    [
        (429, "600", 600),
        (503, "600", 600),
        (500, "600", 30),
        (429, "5", 30),
        (429, "soon", 30),
        (429, "9" * 5000, 86400),
        (429, "Wed, 21 Oct 2015 07:28:00 GMT", 30),
    ],
)
def test_retry_after_only_ever_lengthens_the_wait(
    alice: Any, settings: Any, status: int, asked: str, seconds: int
) -> None:
    settings.WEBHOOKS_BACKOFF_SECONDS = 30
    _make(alice)
    (delivery,) = services.emit(alice, "a", {})

    with mock.patch.object(services._opener, "open", side_effect=_refusal(status, asked)):
        services.deliver_due()

    delivery.refresh_from_db()
    assert delivery.next_attempt_at is not None
    wait = delivery.next_attempt_at - timezone.now()
    assert abs(wait.total_seconds() - seconds) < 5


def test_a_long_retry_schedule_does_not_crash_the_run(alice: Any, settings: Any) -> None:
    """`30 * 2**49` seconds is past what a date can hold, and the run died recording it."""
    settings.WEBHOOKS_MAX_ATTEMPTS = 100
    _make(alice)
    (delivery,) = services.emit(alice, "a", {})
    Delivery.objects.update(attempts=49)

    with mock.patch.object(services._opener, "open", side_effect=OSError("down")):
        services.deliver_due()

    delivery.refresh_from_db()
    assert delivery.attempts == 50
    assert services.backoff(50) == timedelta(days=1)


def test_failed_deliveries_are_queued_again_within_the_cap(
    alice: Any, bob: Any, settings: Any
) -> None:
    settings.WEBHOOKS_MANUAL_SENDS_PER_HOUR = 3
    made = _make(alice, "failed", "failed", "failed", "failed", "succeeded")
    services.ping(alice, made.id)

    assert services.redeliver_failed(alice, made.id) == {"queued": 2, "remaining": 2}
    waiting = made.deliveries.filter(status=DeliveryStatus.PENDING, event__startswith="e.")
    assert set(waiting.values_list("event", flat=True)) == {"e.0", "e.1"}
    with pytest.raises(ApiError) as refused:
        services.redeliver_failed(alice, made.id)
    assert refused.value.status == 429
    with pytest.raises(ApiError) as hidden:
        services.redeliver_failed(bob, made.id)
    assert hidden.value.status == 404


def test_a_window_ending_mid_count_opens_the_next_one() -> None:
    """The cache drops a key between `add` and `incr`, which used to be a 500."""
    with mock.patch.object(type(cache._connections["default"]), "add", return_value=False):
        guard_rate("gone", 1, 60)
    with pytest.raises(ApiError):
        guard_rate("gone", 1, 60)
    assert take_rate("other", 5, 60, wanted=8) == 5


def test_over_rest(alice: Any) -> None:
    made = _make(alice, "failed")
    client = Client(HTTP_AUTHORIZATION=f"Bearer {access_token(alice)}")
    base = f"/api/v1/webhooks/{made.id}"

    listed = client.get(f"{base}/deliveries?status=failed").json()["data"]
    again = client.post(f"{base}/deliveries/redeliver-failed")
    bare = client.post(f"{base}/rotate-secret")
    graced = client.post(f"{base}/rotate-secret?grace_minutes=5")

    assert len(listed) == 1
    assert (again.status_code, again.json()["data"]) == (202, {"queued": 1, "remaining": 0})
    assert bare.json()["data"]["previous_secret_expires_at"] == ""
    assert graced.json()["data"]["previous_secret_expires_at"]


@pytest.mark.skipif(not apps.is_installed("apps.shop"), reason="needs the shop")
def test_a_paid_order_becomes_an_event_only_when_asked_for(alice: Any, settings: Any) -> None:
    from apps.shop import signals

    order = {"id": 7, "number": "A1", "user_id": alice.pk, "total": "9.90", "currency": "USD"}
    made = _make(alice)
    signals._send(signals.order_paid, {"order": order})
    assert not made.deliveries.exists()

    settings.WEBHOOKS_APP_EVENTS = True
    signals._send(signals.order_paid, {"order": order})

    sent = made.deliveries.get()
    assert sent.event == "shop.order.paid"
    assert sent.payload == {"id": 7, "number": "A1", "total": "9.90", "currency": "USD"}


@pytest.mark.skipif(not apps.is_installed("apps.wallet"), reason="needs the wallet")
def test_a_settled_movement_becomes_an_event(
    alice: Any, settings: Any, django_capture_on_commit_callbacks: Any
) -> None:
    from decimal import Decimal

    from apps.wallet.services import wallet_service

    settings.WEBHOOKS_APP_EVENTS = True
    made = _make(alice)
    with django_capture_on_commit_callbacks(execute=True):
        wallet_service.adjust(
            alice, kind="bonus", amount=Decimal("5"), reason="gift", reference="g1", by=alice
        )

    sent = made.deliveries.get(event="wallet.entry.settled")
    assert sent.payload["amount"].startswith("5")
    assert "metadata" not in sent.payload and "description" not in sent.payload


@pytest.mark.skipif(not apps.is_installed("apps.club"), reason="needs the club")
def test_a_new_level_becomes_an_event(
    alice: Any, settings: Any, django_capture_on_commit_callbacks: Any
) -> None:
    from apps.club.models import Club, ClubStatus
    from apps.club.services import club_service

    settings.WEBHOOKS_APP_EVENTS = True
    made = _make(alice)
    Club.objects.create(name="C", slug="c", status=str(ClubStatus.ACTIVE))
    club_service.set_levels(
        "c",
        [
            {"position": 1, "name": "Start", "xp_required": 0},
            {"position": 2, "name": "Silver", "xp_required": 10},
        ],
    )
    club_service.add_member(alice, "c")
    with django_capture_on_commit_callbacks(execute=True):
        club_service.grant(alice, xp=10, reason="r", reference="x")

    sent = made.deliveries.get(event="club.level.changed")
    assert sent.payload == {"club": "c", "level": "Silver", "position": 2}
