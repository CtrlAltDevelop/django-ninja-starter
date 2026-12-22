"""Evaluating flags, and the staff operations every transport shares.

A flag's definition -- switch, rollout and overrides -- is cached per key and
dropped by :mod:`apps.flags.signals` whenever the flag or an override is saved
or deleted, so evaluation costs one cache read in the steady state.
"""

import hashlib
import re
from typing import Any

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction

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
    """Drop one flag's cached definition."""
    cache.delete(_cache_key(key))


def bucket(key: str, user_id: Any) -> int:
    """A stable number in 0..99 for one account and one flag.

    Hashed with the key so each flag admits a different slice of accounts, and
    raising a percentage only ever adds accounts to the ones already admitted.
    """
    digest = hashlib.sha256(f"{key}:{user_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 100


def _build(flag: Flag | None) -> dict[str, Any]:
    if flag is None:
        return MISSING
    return {
        "is_enabled": flag.is_enabled,
        "rollout_percentage": flag.rollout_percentage,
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


def _evaluate(key: str, definition: dict[str, Any], user: Any) -> bool:
    if not definition:
        return False
    user_id = getattr(user, "pk", None) if getattr(user, "is_authenticated", False) else None
    if user_id is not None and user_id in definition["overrides"]:
        return bool(definition["overrides"][user_id])
    if not definition["is_enabled"]:
        return False
    rollout = definition["rollout_percentage"]
    if rollout is None or rollout >= 100:
        return True
    if user_id is None:
        return False
    return bucket(key, user_id) < rollout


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
        {"key": key, "enabled": _evaluate(key, definitions.get(key, MISSING), user)} for key in keys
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
        "overrides": [
            {"user_id": str(user_id), "is_enabled": enabled}
            for user_id, enabled in flag.overrides.order_by("user_id").values_list(
                "user_id", "is_enabled"
            )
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
) -> dict[str, Any]:
    """Create or replace one flag."""
    _require_staff(actor)
    if not KEY_PATTERN.match(key):
        raise FlagError("A key is 1-100 letters, digits, hyphens or underscores.")
    if rollout_percentage is not None and not 0 <= rollout_percentage <= 100:
        raise FlagError("rollout_percentage must be between 0 and 100.")
    flag, _ = Flag.objects.update_or_create(
        key=key,
        defaults={
            "is_enabled": is_enabled,
            "rollout_percentage": rollout_percentage,
            "description": description,
        },
    )
    return _row(flag)


def delete_flag(actor: Any, key: str) -> None:
    _require_staff(actor)
    deleted, _ = Flag.objects.filter(key=key).delete()
    if not deleted:
        raise FlagNotFound(f"No flag {key!r}.")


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
    return _row(flag)
