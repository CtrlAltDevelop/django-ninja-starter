"""Muting a level."""

from typing import Any
from unittest import mock

import pytest
from django.contrib.auth import get_user_model

from apps.notifications import events
from apps.notifications.services import notification_service
from infrastructure.common.errors import ApiError


def test_a_muted_level_arrives_read_and_is_not_pushed(
    db: None, django_capture_on_commit_callbacks: Any
) -> None:
    make = get_user_model().objects.create_user
    alice, bob = make(username="al", email="al@example.test"), make(username="bo")
    notification_service.set_preferences(alice, ["info"])

    with mock.patch.object(events, "publish") as pushed:
        events.notify_user(alice, "quiet")
        events.notify_user(alice, "loud", level="error")
        events.notify_user(bob, "other account")

    assert [call.args[0].subject for call in pushed.call_args_list] == ["loud", "other account"]
    assert notification_service.unread_count(alice) == 1
    assert notification_service.count(alice) == 2
    assert notification_service.preferences(bob) == {"muted_levels": [], "email_digest": False}


def test_an_unknown_level_is_refused(db: None) -> None:
    user = get_user_model().objects.create_user(username="x")

    with pytest.raises(ApiError):
        notification_service.set_preferences(user, ["shouting"])
