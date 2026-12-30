"""Address allowlists, hourly limits, editing a live key and the expiry warning."""

from datetime import timedelta
from typing import Any
from unittest import mock

import pytest
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import Client, RequestFactory
from django.utils import timezone
from ninja.errors import HttpError

from apps.apikeys import services
from apps.apikeys.auth import ApiKeyAuth
from apps.apikeys.models import ApiKey
from apps.apikeys.tests.conftest import access_token
from infrastructure.common.errors import ApiError


def make(user: Any, **extra: Any) -> dict[str, Any]:
    return services.create_key(user, "ci", ["reports:read"], **extra)


def present(key: str, **meta: str) -> Any:
    return ApiKeyAuth("reports:read")(RequestFactory().get("/", HTTP_X_API_KEY=key, **meta))


def test_a_key_works_only_from_its_addresses(alice: Any) -> None:
    key = make(alice, allowed_ips=["203.0.113.0/24", "2001:db8::7"])["key"]

    assert present(key, REMOTE_ADDR="203.0.113.9") == alice
    assert present(key, REMOTE_ADDR="::ffff:203.0.113.9") == alice
    assert present(key, REMOTE_ADDR="2001:db8::7") == alice
    for refused in ("198.51.100.1", "2001:db8::8", ""):
        with pytest.raises(HttpError) as refusal:
            present(key, REMOTE_ADDR=refused)
        assert refusal.value.status_code == 403


def test_a_forwarded_address_counts_only_behind_a_declared_proxy(alice: Any, settings: Any) -> None:
    key = make(alice, allowed_ips=["203.0.113.9"])["key"]
    claim = {"HTTP_X_FORWARDED_FOR": "203.0.113.9", "REMOTE_ADDR": "10.0.0.1"}

    with pytest.raises(HttpError):
        present(key, **claim)
    settings.TRUSTED_PROXY_COUNT = 1
    assert present(key, **claim) == alice
    with pytest.raises(HttpError):
        present(key, **{**claim, "HTTP_X_FORWARDED_FOR": "203.0.113.9, 198.51.100.1"})


def test_a_key_stops_at_its_hourly_limit_and_others_do_not(alice: Any) -> None:
    limited, free = make(alice, requests_per_hour=2)["key"], make(alice)["key"]

    assert [present(limited), present(limited)] == [alice, alice]
    with pytest.raises(ApiError) as refused:
        present(limited)
    assert refused.value.status == 429
    assert present(free) == alice


@pytest.mark.parametrize(
    "bad",
    [
        {"allowed_ips": ["10.0.0.1/8"]},
        {"allowed_ips": ["home"]},
        {"allowed_ips": ["10.0.0.1"] * 51},
        {"requests_per_hour": -1},
    ],
)
def test_a_limit_that_means_nothing_is_refused(alice: Any, bad: dict[str, Any]) -> None:
    with pytest.raises(ApiError):
        make(alice, **bad)
    made = make(alice)
    with pytest.raises(ApiError):
        services.update_key(alice, made["id"], **bad)


def test_editing_changes_what_was_given_and_keeps_the_key(alice: Any, bob: Any) -> None:
    made = make(alice)

    changed = services.update_key(
        alice, made["id"], name="nightly", scopes=["reports:write"], allowed_ips=["10.0.0.1"]
    )

    assert (changed["name"], changed["scopes"]) == ("nightly", ["reports:write"])
    assert changed["allowed_ips"] == ["10.0.0.1/32"]
    assert services.authenticate(made["key"]) is not None
    for user, fields in ((bob, {"name": "x"}), (alice, {}), (alice, {"scopes": ["root"]})):
        with pytest.raises(ApiError):
            services.update_key(user, made["id"], **fields)
    services.revoke_key(alice, made["id"])
    with pytest.raises(ApiError) as gone:
        services.update_key(alice, made["id"], name="x")
    assert gone.value.status == 404


def test_rotation_keeps_the_limits(alice: Any) -> None:
    made = make(alice, allowed_ips=["10.0.0.1"], requests_per_hour=5)

    fresh = services.rotate_key(alice, made["id"], 10)

    assert (fresh["allowed_ips"], fresh["requests_per_hour"]) == (["10.0.0.1/32"], 5)


def test_patch_over_rest(alice: Any) -> None:
    made = make(alice)

    answer = Client(HTTP_AUTHORIZATION=f"Bearer {access_token(alice)}").patch(
        f"/api/v1/api-keys/{made['id']}",
        {"requests_per_hour": 10},
        content_type="application/json",
    )

    assert answer.status_code == 200, answer.content
    assert answer.json()["data"]["requests_per_hour"] == 10
    assert "key" not in answer.json()["data"]


def test_owners_are_warned_once(alice: Any) -> None:
    soon = make(alice, expires_in_days=3)
    make(alice, expires_in_days=30)
    services.revoke_key(alice, make(alice, expires_in_days=3)["id"])

    call_command("apikeys_expiring")
    call_command("apikeys_expiring")

    assert [message.to for message in mail.outbox] == [["alice@example.test"]]
    assert soon["prefix"] in mail.outbox[0].body and soon["key"] not in mail.outbox[0].body
    with pytest.raises(CommandError):
        call_command("apikeys_expiring", "--days=0")


def test_one_mail_failure_neither_stops_the_rest_nor_is_forgotten(alice: Any, bob: Any) -> None:
    make(alice, expires_in_days=1)
    make(bob, expires_in_days=1)

    with mock.patch.object(services, "send_mail", side_effect=[OSError("down"), 1]):
        assert services.warn_expiring() == 1

    assert ApiKey.objects.filter(expiry_warned_at__isnull=True).count() == 1
    assert services.warn_expiring() == 1


def test_a_rotated_key_is_not_warned_about(alice: Any) -> None:
    services.rotate_key(alice, make(alice)["id"], 60)
    ApiKey.objects.filter(expires_at__lt=timezone.now() + timedelta(days=1)).get()

    assert services.warn_expiring() == 0


def test_a_name_with_a_newline_is_still_warned_about(alice: Any) -> None:
    ApiKey.objects.filter(pk=make(alice, expires_in_days=1)["id"]).update(name="deploy\nbot")

    assert services.warn_expiring() == 1
    assert mail.outbox[0].subject == "Your API key deploy bot expires soon"
