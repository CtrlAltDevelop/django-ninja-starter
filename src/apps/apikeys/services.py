"""Issue, list, revoke and check API keys."""

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta
from ipaddress import ip_address, ip_network
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.apikeys.models import ApiKey
from infrastructure.common.errors import ApiError
from infrastructure.common.responses import ResponseTitle
from infrastructure.oauth.core.tokens import generate_token, hash_token

logger = logging.getLogger(__name__)

KEY_PREFIX = "dnk_"
SHOWN_LENGTH = 12
DEFAULT_DAYS = 90
MAX_DAYS = 365
MAX_GRACE_MINUTES = 7 * 24 * 60
MAX_IP_RANGES = 50
MAX_REQUESTS_PER_HOUR = 1_000_000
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
        "allowed_ips": record.allowed_ips,
        "requests_per_hour": record.requests_per_hour,
    }


def _clean_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 100:
        raise ApiError("A name of 100 characters or fewer is required.")
    return name


def _clean_scopes(scopes: Sequence[str]) -> list[str]:
    wanted = sorted(set(scopes))
    if not wanted or not set(wanted) <= set(settings.API_KEY_SCOPES):
        allowed = ", ".join(settings.API_KEY_SCOPES) or "none are configured"
        raise ApiError(f"Choose at least one allowed scope ({allowed}).")
    return wanted


def _clean_ips(ranges: Sequence[str]) -> list[str]:
    """Addresses and CIDR ranges, each written the one canonical way."""
    if len(ranges) > MAX_IP_RANGES:
        raise ApiError(f"A key can name at most {MAX_IP_RANGES} addresses or ranges.")
    try:
        return sorted({str(ip_network(item.strip())) for item in ranges})
    except ValueError as error:
        raise ApiError(f"Not an IP address or CIDR range: {error}.") from None


def _clean_rate(requests_per_hour: int) -> int:
    if not 0 <= requests_per_hour <= MAX_REQUESTS_PER_HOUR:
        raise ApiError(f"requests_per_hour is between 0 and {MAX_REQUESTS_PER_HOUR}.")
    return requests_per_hour


def create_key(
    user: Any,
    name: str,
    scopes: Sequence[str],
    expires_in_days: int = DEFAULT_DAYS,
    *,
    allowed_ips: Sequence[str] = (),
    requests_per_hour: int = 0,
) -> dict[str, Any]:
    """The answer is the only place the key itself ever appears."""
    name, wanted = _clean_name(name), _clean_scopes(scopes)
    ranges, rate = _clean_ips(allowed_ips), _clean_rate(requests_per_hour)
    if not 1 <= expires_in_days <= MAX_DAYS:
        raise ApiError(f"A key lasts between 1 and {MAX_DAYS} days.")
    key = KEY_PREFIX + generate_token(32)
    record = ApiKey.objects.create(
        user=user,
        name=name,
        prefix=key[:SHOWN_LENGTH],
        key_hash=hash_token(key),
        scopes=wanted,
        allowed_ips=ranges,
        requests_per_hour=rate,
        expires_at=timezone.now() + timedelta(days=expires_in_days),
    )
    return {**_data(record), "key": key}


def list_keys(user: Any) -> list[dict[str, Any]]:
    return [_data(record) for record in ApiKey.objects.filter(user=user)]


def update_key(
    user: Any,
    key_id: str | UUID,
    *,
    name: str | None = None,
    scopes: Sequence[str] | None = None,
    allowed_ips: Sequence[str] | None = None,
    requests_per_hour: int | None = None,
) -> dict[str, Any]:
    """Change what was given on a live key. The key itself stays the same."""
    changes: dict[str, Any] = {}
    if name is not None:
        changes["name"] = _clean_name(name)
    if scopes is not None:
        changes["scopes"] = _clean_scopes(scopes)
    if allowed_ips is not None:
        changes["allowed_ips"] = _clean_ips(allowed_ips)
    if requests_per_hour is not None:
        changes["requests_per_hour"] = _clean_rate(requests_per_hour)
    if not changes:
        raise ApiError("Supply at least one field to update.")
    with transaction.atomic():
        record = _live_locked(user, key_id)
        for field, value in changes.items():
            setattr(record, field, value)
        record.save(update_fields=list(changes))
    return _data(record)


def _live_locked(user: Any, key_id: str | UUID) -> ApiKey:
    """One of this account's working keys, locked. Call inside ``atomic()``."""
    try:
        return ApiKey.objects.select_for_update().get(
            user=user, id=UUID(str(key_id)), revoked_at__isnull=True, expires_at__gt=timezone.now()
        )
    except (ApiKey.DoesNotExist, ValueError):
        raise ApiError(
            "No such active API key.", status=404, title=ResponseTitle.NOT_FOUND
        ) from None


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
    """Issue a replacement with the same name, scopes and limits.

    The old key keeps working for ``grace_minutes`` and never longer than it
    already would have.
    """
    if not 0 <= grace_minutes <= MAX_GRACE_MINUTES:
        raise ApiError(f"The grace period is between 0 and {MAX_GRACE_MINUTES} minutes.")
    with transaction.atomic():
        now = timezone.now()
        old = _live_locked(user, key_id)
        replacement = create_key(
            user,
            old.name,
            old.scopes,
            expires_in_days,
            allowed_ips=old.allowed_ips,
            requests_per_hour=old.requests_per_hour,
        )
        old.expires_at = min(old.expires_at, now + timedelta(minutes=grace_minutes))
        # Its owner has just replaced it, so there is nothing left to warn about.
        old.expiry_warned_at = now
        old.save(update_fields=["expires_at", "expiry_warned_at"])
    return replacement


def allows_ip(record: ApiKey, address: str | None) -> bool:
    if not record.allowed_ips:
        return True
    if address is None:
        return False
    ip = ip_address(address)
    # A dual-stack socket reports an IPv4 peer as `::ffff:a.b.c.d`.
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return any(ip in ip_network(item) for item in record.allowed_ips)


def warn_expiring(within_days: int = 7) -> int:
    """Mail the owner of every working key about to expire, once a key."""
    now = timezone.now()
    due = ApiKey.objects.select_related("user").filter(
        revoked_at__isnull=True,
        expiry_warned_at__isnull=True,
        expires_at__gt=now,
        expires_at__lte=now + timedelta(days=within_days),
        user__is_active=True,
    )
    sent = 0
    for record in due.exclude(user__email__isnull=True).exclude(user__email="").iterator():
        mine = ApiKey.objects.filter(pk=record.pk, expiry_warned_at__isnull=True)
        if not mine.update(expiry_warned_at=now):
            continue  # Another run took it.
        name = " ".join(record.name.split())  # a newline in a subject fails the send
        try:
            send_mail(
                f"Your API key {name} expires soon",
                f"The API key {name} ({record.prefix}...) stops working on "
                f"{record.expires_at:%Y-%m-%d %H:%M} UTC. Rotate it before then.",
                None,
                [record.user.email],
            )
        except Exception:
            # One bad address must not stop the rest; the next run tries this one again.
            logger.exception("Could not warn about API key %s", record.pk)
            ApiKey.objects.filter(pk=record.pk).update(expiry_warned_at=None)
        else:
            sent += 1
    return sent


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
