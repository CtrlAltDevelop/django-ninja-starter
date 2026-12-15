"""Pruning is off until a window is set, and never touches anything still live."""

from datetime import timedelta
from io import StringIO
from typing import Any

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import RequestFactory
from django.utils import timezone

pytestmark = pytest.mark.skipif(
    not apps.is_installed("infrastructure.auth.core")
    or not apps.is_installed("infrastructure.oauth.rotation")
    or not apps.is_installed("apps.webhooks"),
    reason="needs the auth, rotation and webhook apps",
)

EVERYTHING = {
    "RETENTION_TOKENS_DAYS": 30,
    "RETENTION_AUTH_EVENTS_DAYS": 30,
    "RETENTION_WEBHOOK_DELIVERIES_DAYS": 30,
}


def run(*arguments: str) -> str:
    out = StringIO()
    call_command("prune", *arguments, stdout=out)
    return out.getvalue()


def seed() -> dict[str, Any]:
    """One stale and one fresh row in every category."""
    from apps.webhooks.models import Delivery, DeliveryStatus, Endpoint
    from infrastructure.auth.core.models import AuthEvent
    from infrastructure.auth.core.sessions import issue_credentials
    from infrastructure.oauth.rotation.models import (
        RotatingAccessToken,
        RotatingRefreshToken,
        TokenFamily,
    )

    user = get_user_model().objects.create_user(username="pruned")
    old = timezone.now() - timedelta(days=90)
    for _ in range(2):
        issue_credentials(RequestFactory().post("/"), user, method="password")
    stale = TokenFamily.objects.order_by("created_at")[0]
    for queryset in (
        TokenFamily.objects.filter(pk=stale.pk),
        RotatingRefreshToken.objects.filter(family=stale),
        RotatingAccessToken.objects.filter(family=stale),
    ):
        queryset.update(expires_at=old)

    events = [AuthEvent.objects.create(event_type="logout", user=user) for _ in range(2)]
    AuthEvent.objects.filter(pk=events[0].pk).update(created_at=old)

    endpoint = Endpoint.objects.create(owner=user, url="https://x.test", events=["a"], secret="s")
    deliveries = [
        Delivery.objects.create(endpoint=endpoint, event="a", status=status)
        for status in (DeliveryStatus.SUCCEEDED, DeliveryStatus.PENDING, DeliveryStatus.FAILED)
    ]
    Delivery.objects.filter(pk__in=[deliveries[0].pk, deliveries[1].pk]).update(created_at=old)
    return {"families": TokenFamily, "events": AuthEvent, "deliveries": Delivery}


def counts(models: dict[str, Any]) -> list[int]:
    return [model.objects.count() for model in models.values()]


def test_nothing_is_pruned_by_default(db: None) -> None:
    models = seed()

    output = run()

    assert counts(models) == [2, 2, 3]
    assert output.count("off") == 3


def test_a_dry_run_counts_and_deletes_nothing(db: None, settings: Any) -> None:
    for name, value in EVERYTHING.items():
        setattr(settings, name, value)
    models = seed()

    output = run("--dry-run")

    assert counts(models) == [2, 2, 3]
    assert "Would delete 1 oauth_rotation.TokenFamily" in output
    assert "Would delete 1 auth_core.AuthEvent" in output
    assert "Would delete 1 webhooks.Delivery" in output


def test_only_expired_and_finished_rows_past_the_window_go(db: None, settings: Any) -> None:
    for name, value in EVERYTHING.items():
        setattr(settings, name, value)
    models = seed()

    run()

    assert counts(models) == [1, 1, 2]
    assert models["families"].objects.get().is_active
    # The old delivery still waiting to be sent is not history yet.
    assert models["deliveries"].objects.filter(status="pending").count() == 1


def test_a_negative_window_is_refused(db: None, settings: Any) -> None:
    settings.RETENTION_TOKENS_DAYS = -1

    with pytest.raises(CommandError, match="negative"):
        run()
