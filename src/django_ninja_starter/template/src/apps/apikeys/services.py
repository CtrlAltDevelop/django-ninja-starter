"""Issue, list, revoke and check API keys."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.apikeys.models import ApiKey
from infrastructure.common.errors import ApiError
from infrastructure.common.responses import ResponseTitle
from infrastructure.oauth.core.tokens import generate_token, hash_token

KEY_PREFIX = "dnk_"
SHOWN_LENGTH = 12
DEFAULT_DAYS = 90
MAX_DAYS = 365
MAX_GRACE_MINUTES = 7 * 24 * 60
# How stale `last_used_at` may be, so a busy key is not a write per request.
TOUCH_AFTER = timedelta(minutes=1)


def _stamp(value: datetime | None) -> str:
    return value.isoformat() if value else ""


def _data(record: ApiKey) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "name": record.name,
        "prefix": record.prefix,
        "scopes": record.scopes,
        "created_at": _stamp(record.created_at),
        "expires_at": _stamp(record.expires_at),
        "revoked_at": _stamp(record.revoked_at),
        "last_used_at": _stamp(record.last_used_at),
    }


def create_key(
    user: Any, name: str, scopes: Sequence[str], expires_in_days: int = DEFAULT_DAYS
) -> dict[str, Any]:
    """The answer is the only place the key itself ever appears."""
    name = name.strip()
    if not name or len(name) > 100:
        raise ApiError("A name of 100 characters or fewer is required.")
    wanted = sorted(set(scopes))
    if not wanted or not set(wanted) <= set(settings.API_KEY_SCOPES):
        allowed = ", ".join(settings.API_KEY_SCOPES) or "none are configured"
        raise ApiError(f"Choose at least one allowed scope ({allowed}).")
    if not 1 <= expires_in_days <= MAX_DAYS:
        raise ApiError(f"A key lasts between 1 and {MAX_DAYS} days.")
    key = KEY_PREFIX + generate_token(32)
    record = ApiKey.objects.create(
        user=user,
        name=name,
        prefix=key[:SHOWN_LENGTH],
        key_hash=hash_token(key),
        scopes=wanted,
        expires_at=timezone.now() + timedelta(days=expires_in_days),
    )
    return {**_data(record), "key": key}


def list_keys(user: Any) -> list[dict[str, Any]]:
    return [_data(record) for record in ApiKey.objects.filter(user=user)]


def revoke_key(user: Any, key_id: str | UUID) -> None:
    try:
        record = ApiKey.objects.get(user=user, id=UUID(str(key_id)))
    except (ApiKey.DoesNotExist, ValueError):
        raise ApiError("No such API key.", status=404, title=ResponseTitle.NOT_FOUND) from None
    ApiKey.objects.filter(pk=record.pk, revoked_at__isnull=True).update(revoked_at=timezone.now())


def rotate_key(
    user: Any,
    key_id: str | UUID,
    grace_minutes: int = 0,
    expires_in_days: int = DEFAULT_DAYS,
) -> dict[str, Any]:
    """Issue a replacement with the same name and scopes.

    The old key keeps working for ``grace_minutes`` and never longer than it
    already would have.
    """
    if not 0 <= grace_minutes <= MAX_GRACE_MINUTES:
        raise ApiError(f"The grace period is between 0 and {MAX_GRACE_MINUTES} minutes.")
    with transaction.atomic():
        now = timezone.now()
        try:
            old = ApiKey.objects.select_for_update().get(
                user=user, id=UUID(str(key_id)), revoked_at__isnull=True, expires_at__gt=now
            )
        except (ApiKey.DoesNotExist, ValueError):
            raise ApiError(
                "No such active API key.", status=404, title=ResponseTitle.NOT_FOUND
            ) from None
        replacement = create_key(user, old.name, old.scopes, expires_in_days)
        old.expires_at = min(old.expires_at, now + timedelta(minutes=grace_minutes))
        old.save(update_fields=["expires_at"])
    return replacement


def authenticate(key: str) -> ApiKey | None:
    """The live record for a presented key, or ``None``."""
    now = timezone.now()
    record = (
        ApiKey.objects.select_related("user")
        .filter(key_hash=hash_token(key), revoked_at__isnull=True, expires_at__gt=now)
        .first()
    )
    if record is None or not record.user.is_active:
        return None
    if record.last_used_at is None or now - record.last_used_at > TOUCH_AFTER:
        ApiKey.objects.filter(pk=record.pk).update(last_used_at=now)
    return record
