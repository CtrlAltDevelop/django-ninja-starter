"""Reading a chosen set, notifications that expire, and the email digest."""

import json
import uuid
from datetime import timedelta
from io import StringIO
from typing import Any
from unittest import mock

import pytest
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import Client
from django.utils import timezone

from apps.notifications import digest
from apps.notifications.events import notify_everyone, notify_user, notify_users
from apps.notifications.models import Notification, NotificationPreference
from apps.notifications.services import MAX_PAGE, NotificationNotFound, notification_service
from apps.notifications.tests.conftest import access_token
from infrastructure.common.errors import ApiError

BASE = "/api/v1/notifications"


def test_a_chosen_set_is_read_and_nothing_else(alice: Any, bob: Any) -> None:
    first, second, left = (notify_user(alice, f"n{n}") for n in range(3))
    hers = notify_user(bob, "private")

    result = notification_service.mark_many_read(
        alice, [first.pk, second.pk, hers.pk, uuid.uuid4()]
    )

    assert result == {"count": 2, "unread": 1}
    assert notification_service.get(alice, left.pk)["read"] is False
    assert not hers.receipts.exists()
    assert notification_service.mark_many_read(alice, [first.pk])["count"] == 0


def test_a_set_that_is_too_large_or_malformed_is_refused(alice: Any) -> None:
    for bad in ([uuid.uuid4() for _ in range(MAX_PAGE + 1)], ["nope"]):
        with pytest.raises(ApiError):
            notification_service.mark_many_read(alice, bad)


def test_an_expired_notification_is_gone_from_every_view(alice: Any) -> None:
    past, future = (timezone.now() + timedelta(hours=hours) for hours in (-1, 1))
    gone = notify_user(alice, "flash sale", expires_at=past)
    notify_everyone("old banner", expires_at=past)
    (kept,) = notify_users([alice], "still on", expires_at=future)

    rows = notification_service.list(alice)

    assert [row["subject"] for row in rows] == ["still on"]
    assert rows[0]["expires_at"] == kept.expires_at.isoformat()  # type: ignore[union-attr]
    assert notification_service.unread_count(alice) == notification_service.count(alice) == 1
    with pytest.raises(NotificationNotFound):
        notification_service.get(alice, gone.pk)


def _digest() -> str:
    out = StringIO()
    call_command("notifications_digest", stdout=out)
    return out.getvalue().strip()


def test_the_digest_goes_once_to_those_who_asked(alice: Any, bob: Any) -> None:
    notification_service.set_preferences(alice, email_digest=True)
    notify_user(bob, "bob never asked")
    seen = notify_user(alice, "already read")
    notification_service.mark_read(alice, seen.pk)
    for number in range(digest.MAX_LINES + 2):
        notify_user(alice, f"item {number}")

    assert _digest() == "Sent 1 digest(s)."
    (message,) = mail.outbox
    assert message.to == [alice.email]
    assert "22 unread" in message.subject
    assert "...and 2 more." in message.body and "already read" not in message.body
    assert _digest() == "Sent 0 digest(s)."

    notify_user(alice, "news")
    assert _digest() == "Sent 1 digest(s)."
    assert mail.outbox[-1].body == "- news"


def test_a_refused_mail_is_tried_again_and_does_not_stop_the_rest(alice: Any, bob: Any) -> None:
    for user in (alice, bob):
        notification_service.set_preferences(user, email_digest=True)
        notify_user(user, "hello")

    with (
        mock.patch.object(digest, "send_mail", side_effect=[OSError("down"), 1]),
        pytest.raises(CommandError, match="1 digest"),
    ):
        _digest()

    assert NotificationPreference.objects.filter(digest_sent_at=None).count() == 1
    assert _digest() == "Sent 1 digest(s)."


def test_a_digest_another_run_took_is_not_sent_twice(alice: Any) -> None:
    notification_service.set_preferences(alice, email_digest=True)
    notify_user(alice, "hello")
    real = Notification.objects.for_user

    def taken(*args: Any, **kwargs: Any) -> Any:
        NotificationPreference.objects.update(digest_sent_at=timezone.now())
        return real(*args, **kwargs)

    with mock.patch.object(type(Notification.objects), "for_user", side_effect=taken):
        assert digest.send_digests() == (0, 0)
    assert mail.outbox == []


def test_changing_one_preference_leaves_the_other(alice: Any) -> None:
    notification_service.set_preferences(alice, ["info"])
    notification_service.set_preferences(alice, email_digest=True)

    assert notification_service.preferences(alice) == {
        "muted_levels": ["info"],
        "email_digest": True,
    }


def test_over_rest(alice: Any) -> None:
    client = Client(HTTP_AUTHORIZATION=f"Bearer {access_token(alice)}")
    made = notify_user(alice, "one")

    def send(method: str, path: str, body: Any) -> Any:
        return client.generic(method, f"{BASE}{path}", json.dumps(body), "application/json")

    assert send("POST", "/read", {"ids": [str(made.pk)]}).json()["data"] == {
        "count": 1,
        "unread": 0,
    }
    too_many = [str(uuid.uuid4()) for _ in range(MAX_PAGE + 1)]
    assert send("POST", "/read", {"ids": too_many}).status_code == 422
    saved = send("PUT", "/preferences", {"email_digest": True}).json()["data"]
    assert saved == {"muted_levels": [], "email_digest": True}
