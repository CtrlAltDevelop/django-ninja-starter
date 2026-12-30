"""Evaluating flags, and the staff operations every transport shares.

A flag's definition -- switch, rollout and overrides -- is cached per key and
dropped by :mod:`apps.flags.signals` whenever the flag or an override is saved
or deleted, so evaluation costs one cache read in the steady state.
"""

import hashlib
import re
from datetime import datetime
from functools import partial
from typing import Any

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record
from apps.flags.errors import FlagError, FlagNotFound, StaffOnly
from apps.flags.models import Flag, FlagOverride

CACHE_PREFIX = "flags:flag:"
CACHE_SECONDS = 300
KEY_PATTERN = re.compile(r"^[-a-zA-Z0-9_]{1,100}$")
#: What a cache read returns for a key that names no flag, so a missing flag is
#: cached too and a typo in a hot path does not query the database every call.
MISSING: dict[str, Any] = {}


def _cache_key(key: str) -> str:
    return f"{CACHE_PREFIX}{key}"


def forget(key: str) -> None:
    """Drop one flag's cached definition, now and again once this transaction commits.

    Until then other workers still read the old row, and would cache it again.
    """
    cache.delete(_cache_key(key))
    if transaction.get_connection().in_atomic_block:
        transaction.on_commit(partial(cache.delete, _cache_key(key)), robust=True)


def _point(seed: str, size: int) -> int:
    """A stable number in ``0..size-1`` for one seed."""
    return int.from_bytes(hashlib.sha256(seed.encode()).digest()[:8], "big") % size


def bucket(key: str, user_id: Any) -> int:
    """A stable number in 0..99 for one account and one flag.

    Hashed with the key so each flag admits a different slice of accounts, and
    raising a percentage only ever adds accounts to the ones already admitted.
    """
    return _point(f"{key}:{user_id}", 100)


def _build(flag: Flag | None) -> dict[str, Any]:
    if flag is None:
        return MISSING
    return {
        "is_enabled": flag.is_enabled,
        "rollout_percentage": flag.rollout_percentage,
        "starts_at": flag.starts_at,
        "ends_at": flag.ends_at,
        "staff_preview": flag.staff_preview,
        "variants": flag.variants,
        "overrides": {row.user_id: row.is_enabled for row in flag.overrides.all()},
    }


def _definition(key: str) -> dict[str, Any]:
    """The switch, the rollout and every override for one flag, cached.

    ponytail: overrides live in the cached value, so a flag with very many
    overrides makes a large entry; cache per (key, user) if that ever bites.
    """
    found = cache.get(_cache_key(key))
    if found is not None:
        return dict(found)
    definition = _build(Flag.objects.prefetch_related("overrides").filter(key=key).first())
    cache.set(_cache_key(key), definition, CACHE_SECONDS)
    return dict(definition)


def _user_id(user: Any) -> Any:
    return getattr(user, "pk", None) if getattr(user, "is_authenticated", False) else None


def _in_window(definition: dict[str, Any]) -> bool:
    # `.get`: an entry cached by the release before this one has no dates.
    starts_at, ends_at = definition.get("starts_at"), definition.get("ends_at")
    now = timezone.now()
    return not ((starts_at and now < starts_at) or (ends_at and now >= ends_at))


def _evaluate(key: str, definition: dict[str, Any], user: Any) -> bool:
    if not definition:
        return False
    user_id = _user_id(user)
    if user_id is not None and user_id in definition["overrides"]:
        return bool(definition["overrides"][user_id])
    if user_id is not None and definition.get("staff_preview") and getattr(user, "is_staff", False):
        return True
    if not definition["is_enabled"] or not _in_window(definition):
        return False
    rollout = definition["rollout_percentage"]
    if rollout is None or rollout >= 100:
        return True
    if user_id is None:
        return False
    return bucket(key, user_id) < rollout


def _variant(key: str, definition: dict[str, Any], user: Any) -> str:
    """Which group ``user`` falls in, or ``""`` when the flag is off or has none."""
    variants, user_id = definition.get("variants"), _user_id(user)
    if not variants or user_id is None or not _evaluate(key, definition, user):
        return ""
    # Seeded apart from the rollout, or a partial rollout would only ever fill
    # the first groups. Sorted, because a JSON column does not keep an order.
    point = _point(f"{key}:variant:{user_id}", sum(variants.values()))
    for name in sorted(variants):
        point -= variants[name]
        if point < 0:
            return str(name)
    return ""


def variant(key: str, user: Any = None) -> str:
    """The experiment group of ``user`` under ``key``: stable, and ``""`` for nobody's.

    Anonymous callers have no id to group by, so they are never in one.
    """
    return _variant(key, _definition(key), user)


def is_enabled(key: str, user: Any = None) -> bool:
    """Whether ``key`` is on for ``user``. An unknown key is off.

    Anonymous callers get the switch alone when there is no rollout, and are
    left out of a partial rollout: there is no stable id to bucket them by.
    """
    return _evaluate(key, _definition(key), user)


def evaluate_all(user: Any) -> list[dict[str, Any]]:
    """Every flag, evaluated for ``user``: one cache read, and one load for the misses."""
    keys = list(Flag.objects.values_list("key", flat=True))
    cached = cache.get_many([_cache_key(key) for key in keys])
    definitions = {key: cached[_cache_key(key)] for key in keys if _cache_key(key) in cached}
    missing = [key for key in keys if key not in definitions]
    if missing:
        flags = Flag.objects.prefetch_related("overrides").filter(key__in=missing)
        loaded = {flag.key: _build(flag) for flag in flags}
        definitions.update(loaded)
        cache.set_many({_cache_key(k): v for k, v in loaded.items()}, CACHE_SECONDS)
    return [
        {
            "key": key,
            "enabled": _evaluate(key, definitions.get(key, MISSING), user),
            "variant": _variant(key, definitions.get(key, MISSING), user),
        }
        for key in keys
    ]


def _require_staff(user: Any) -> None:
    if not getattr(user, "is_staff", False):
        raise StaffOnly("Only staff manage feature flags.")


def _row(flag: Flag) -> dict[str, Any]:
    return {
        "key": flag.key,
        "description": flag.description,
        "is_enabled": flag.is_enabled,
        "rollout_percentage": flag.rollout_percentage,
        "starts_at": flag.starts_at.isoformat() if flag.starts_at else "",
        "ends_at": flag.ends_at.isoformat() if flag.ends_at else "",
        "staff_preview": flag.staff_preview,
        "variants": flag.variants,
        # Sorted here: ordering in the query would throw the prefetched rows away.
        "overrides": [
            {"user_id": str(row.user_id), "is_enabled": row.is_enabled}
            for row in sorted(flag.overrides.all(), key=lambda row: str(row.user_id))
        ],
    }


def list_flags(actor: Any) -> list[dict[str, Any]]:
    _require_staff(actor)
    return [_row(flag) for flag in Flag.objects.prefetch_related("overrides")]


def get_flag(actor: Any, key: str) -> dict[str, Any]:
    _require_staff(actor)
    flag = Flag.objects.filter(key=key).first()
    if flag is None:
        raise FlagNotFound(f"No flag {key!r}.")
    return _row(flag)


def save_flag(
    actor: Any,
    key: str,
    *,
    is_enabled: bool,
    rollout_percentage: int | None = None,
    description: str = "",
    starts_at: datetime | str | None = None,
    ends_at: datetime | str | None = None,
    staff_preview: bool = False,
    variants: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Create or replace one flag."""
    _require_staff(actor)
    if not KEY_PATTERN.fullmatch(key):
        raise FlagError("A key is 1-100 letters, digits, hyphens or underscores.")
    if rollout_percentage is not None and not 0 <= rollout_percentage <= 100:
        raise FlagError("rollout_percentage must be between 0 and 100.")
    fields = {
        "is_enabled": is_enabled,
        "rollout_percentage": rollout_percentage,
        "description": description,
        "starts_at": _moment(starts_at),
        "ends_at": _moment(ends_at),
        "staff_preview": staff_preview,
        "variants": variants or {},
    }
    return _row(change_flag(actor, key, fields, create=True))


def _moment(value: datetime | str | None) -> datetime | None:
    """A date in whichever form a transport carries it; one with no zone is in ours."""
    if not value:
        return None
    try:
        when = parse_datetime(value) if isinstance(value, str) else value
    except ValueError:
        when = None
    if when is None:
        raise FlagError("Dates are ISO 8601, for example 2027-01-31T09:00:00Z.")
    return timezone.make_aware(when) if timezone.is_naive(when) else when


def change_flag(actor: Any, key: str, fields: dict[str, Any], *, create: bool = False) -> Flag:
    """Write ``fields`` to one flag and record who changed what. ``actor`` may be ``None``."""
    with transaction.atomic():
        # Two saves of a new key at once: `get_or_create` gives both the same row.
        created = Flag.objects.get_or_create(key=key)[1] if create else False
        flag = Flag.objects.select_for_update().filter(key=key).first()
        if flag is None:
            raise FlagNotFound(f"No flag {key!r}.")
        changes = {
            name: [str(getattr(flag, name)), str(value)]
            for name, value in fields.items()
            if created or getattr(flag, name) != value
        }
        for name, value in fields.items():
            setattr(flag, name, value)
        try:
            flag.full_clean()
        except ValidationError as error:
            raise FlagError(" ".join(error.messages)) from None
        flag.save()
        if changes or created:
            record(actor, "flag.saved", flag, {"key": key, **changes})
    return flag


def delete_flag(actor: Any, key: str) -> None:
    _require_staff(actor)
    with transaction.atomic():
        flag = Flag.objects.select_for_update().filter(key=key).first()
        if flag is None:
            raise FlagNotFound(f"No flag {key!r}.")
        record(actor, "flag.deleted", flag, {"key": key})
        flag.delete()


def set_override(actor: Any, key: str, user_id: Any, enabled: bool | None) -> dict[str, Any]:
    """Pin ``key`` on or off for one account, or clear the pin with ``None``."""
    _require_staff(actor)
    flag = Flag.objects.filter(key=key).first()
    if flag is None:
        raise FlagNotFound(f"No flag {key!r}.")
    try:
        target = get_user_model().objects.filter(pk=user_id).first()
    except (ValidationError, ValueError):
        target = None
    if target is None:
        raise FlagNotFound(f"No account {user_id!r}.")
    with transaction.atomic():
        if enabled is None:
            FlagOverride.objects.filter(flag=flag, user=target).delete()
        else:
            FlagOverride.objects.update_or_create(
                flag=flag, user=target, defaults={"is_enabled": enabled}
            )
        record(
            actor,
            "flag.override",
            flag,
            {"key": key, "user_id": str(target.pk), "enabled": enabled},
        )
    return _row(flag)
