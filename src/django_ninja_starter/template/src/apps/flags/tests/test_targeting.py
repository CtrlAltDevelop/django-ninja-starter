"""Dates, staff preview, variants, the command, the audit trail and the cache."""

from collections import Counter
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from typing import Any

import pytest
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.db import transaction
from django.test import Client
from django.utils import timezone

from apps.audit.models import AuditEntry
from apps.flags import services, variant
from apps.flags.errors import FlagError
from apps.flags.models import Flag

pytestmark = pytest.mark.django_db
HOUR = timedelta(hours=1)


@pytest.mark.parametrize(
    ("starts", "ends", "on"),
    [(HOUR, None, False), (-HOUR, None, True), (-HOUR, HOUR, True), (None, -HOUR, False)],
)
def test_a_flag_is_on_only_between_its_dates(
    alice: Any, starts: timedelta | None, ends: timedelta | None, on: bool
) -> None:
    now = timezone.now()
    flag = Flag.objects.create(
        key="sale",
        is_enabled=True,
        starts_at=now + starts if starts else None,
        ends_at=now + ends if ends else None,
    )

    assert services.is_enabled("sale", alice) is on
    flag.overrides.create(user=alice, is_enabled=True)
    assert services.is_enabled("sale", alice) is True


def test_staff_see_a_previewed_flag_first(alice: Any, operator: Any) -> None:
    Flag.objects.create(key="next", staff_preview=True)

    assert services.is_enabled("next", operator) is True
    assert services.is_enabled("next", alice) is False


def test_variants_split_by_weight_and_stay_put() -> None:
    Flag.objects.create(key="exp", is_enabled=True, variants={"b": 1, "a": 3})
    users = [SimpleNamespace(pk=n, is_authenticated=True) for n in range(2000)]

    groups = [variant("exp", user) for user in users]

    counts = Counter(groups)
    assert set(counts) == {"a", "b"} and 1400 < counts["a"] < 1600
    assert groups == [variant("exp", user) for user in users]


def test_nobody_is_in_a_group_of_a_flag_that_is_off_for_them(alice: Any) -> None:
    flag = Flag.objects.create(key="exp", variants={"a": 1, "b": 1})
    assert variant("exp", alice) == ""

    flag.is_enabled = True
    flag.save()
    assert variant("exp", alice) in ("a", "b")
    assert variant("exp") == "" and variant("unknown", alice) == ""


def test_a_partial_rollout_still_fills_every_group() -> None:
    Flag.objects.create(
        key="exp", is_enabled=True, rollout_percentage=10, variants={"a": 1, "b": 1}
    )
    users = [SimpleNamespace(pk=n, is_authenticated=True) for n in range(3000)]

    counts = Counter(variant("exp", user) for user in users)

    assert counts["a"] > 100 and counts["b"] > 100


@pytest.mark.parametrize(
    "fields",
    [
        {"variants": {"only": 1}},
        {"variants": {"a": 0, "b": 1}},
        {"variants": {"a": True, "b": 1}},
        {"variants": {"a b": 1, "c": 1}},
        {"starts_at": "2027-01-02T00:00:00Z", "ends_at": "2027-01-01T00:00:00Z"},
        {"starts_at": "tomorrow"},
        {"starts_at": "2027-13-41T00:00:00Z"},
    ],
)
def test_targeting_that_cannot_work_is_refused(operator: Any, fields: dict[str, Any]) -> None:
    with pytest.raises(FlagError):
        services.save_flag(operator, "bad", is_enabled=True, **fields)
    assert not Flag.objects.exists()


def test_a_key_with_a_trailing_newline_is_refused(operator: Any) -> None:
    """`$` matches before a final newline, so this key was stored and never found again."""
    with pytest.raises(FlagError):
        services.save_flag(operator, "beta\n", is_enabled=True)


def test_every_change_says_who_made_it(operator: Any, alice: Any) -> None:
    services.save_flag(operator, "beta", is_enabled=False)
    services.save_flag(operator, "beta", is_enabled=True)
    services.save_flag(operator, "beta", is_enabled=True)
    services.set_override(operator, "beta", alice.pk, False)
    services.delete_flag(operator, "beta")

    trail = AuditEntry.objects.order_by("created_at")
    assert [entry.action for entry in trail] == [
        "flag.saved",
        "flag.saved",
        "flag.override",
        "flag.deleted",
    ]
    assert trail[1].changes == {"key": "beta", "is_enabled": ["False", "True"]}
    assert {entry.actor_id for entry in trail} == {operator.pk}


def test_the_command_switches_and_lists() -> None:
    def run(*args: str) -> str:
        out = StringIO()
        call_command("flags", *args, stdout=out)
        return out.getvalue().strip()

    assert run("beta", "--create", "--on", "--rollout=25") == "beta: on 25%"
    assert run("beta", "--off") == "beta: off 25%"
    assert run("beta", "--everybody") == "beta: off"
    assert run() == run("beta") == "beta: off"
    assert AuditEntry.objects.filter(action="flag.saved", actor=None).count() == 3
    run("bare", "--create")
    assert AuditEntry.objects.filter(action="flag.saved", actor=None).count() == 4
    for bad in ("nope", "nope --on", "beta --rollout=101", "--on", "a.b --create"):
        with pytest.raises(CommandError):
            run(*bad.split())


@pytest.mark.django_db(transaction=True)
def test_a_read_during_the_save_does_not_bring_the_old_answer_back() -> None:
    """The entry was dropped before the commit, so another worker cached the old row again."""
    flag = Flag.objects.create(key="beta", is_enabled=False)
    services.is_enabled("beta")
    stale = cache.get("flags:flag:beta")
    assert stale is not None

    with transaction.atomic():
        flag.is_enabled = True
        flag.save()
        cache.set("flags:flag:beta", stale)  # what another worker does before we commit

    assert services.is_enabled("beta") is True


def test_an_entry_cached_by_the_previous_release_still_evaluates(alice: Any) -> None:
    cache.set("flags:flag:old", {"is_enabled": True, "rollout_percentage": None, "overrides": {}})

    assert services.is_enabled("old", alice) is True
    assert variant("old", alice) == ""


def test_over_rest(operator: Any) -> None:
    from apps.flags.tests.conftest import bearer

    client = Client(**bearer(operator))
    saved = client.put(
        "/api/v1/flags/exp",
        {
            "is_enabled": True,
            "starts_at": "2026-01-01T00:00:00Z",
            "staff_preview": True,
            "variants": {"a": 1, "b": 2},
        },
        content_type="application/json",
    )

    assert saved.status_code == 200, saved.content
    assert saved.json()["data"]["variants"] == {"a": 1, "b": 2}
    (mine,) = client.get("/api/v1/flags/me").json()["data"]
    assert mine["enabled"] is True and mine["variant"] in ("a", "b")
