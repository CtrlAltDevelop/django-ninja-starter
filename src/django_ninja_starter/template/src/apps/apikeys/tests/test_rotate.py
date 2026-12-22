"""Rotating a key with a grace period."""

from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone

from apps.apikeys import services
from infrastructure.common.errors import ApiError


@pytest.fixture
def scopes(settings: Any) -> list[str]:
    settings.API_KEY_SCOPES = ["read"]
    return ["read"]


def test_the_old_key_lasts_only_for_the_grace_period(
    db: None, django_user_model: Any, scopes: list[str]
) -> None:
    user = django_user_model.objects.create_user(username="a")
    old = services.create_key(user, "ci", scopes)

    new = services.rotate_key(user, old["id"], grace_minutes=10)

    record = services.authenticate(old["key"])
    assert record is not None and record.expires_at <= timezone.now() + timedelta(minutes=10)
    assert services.authenticate(new["key"]) is not None
    assert (new["name"], new["scopes"]) == ("ci", scopes)

    services.rotate_key(user, old["id"])
    assert services.authenticate(old["key"]) is None


def test_rotation_is_owned_bounded_and_refuses_dead_keys(
    db: None, django_user_model: Any, scopes: list[str]
) -> None:
    user = django_user_model.objects.create_user(username="a")
    other = django_user_model.objects.create_user(username="b")
    key = services.create_key(user, "ci", scopes)

    with pytest.raises(ApiError):
        services.rotate_key(other, key["id"])
    with pytest.raises(ApiError):
        services.rotate_key(user, key["id"], grace_minutes=services.MAX_GRACE_MINUTES + 1)
    services.revoke_key(user, key["id"])
    with pytest.raises(ApiError):
        services.rotate_key(user, key["id"])
