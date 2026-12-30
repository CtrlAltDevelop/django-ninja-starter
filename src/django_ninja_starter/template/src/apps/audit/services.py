"""Writing and reading the audit log. Every transport goes through here."""

from datetime import datetime
from typing import Any

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Model

from apps.audit.models import AuditEntry
from infrastructure.common.client_ip import trusted_ip
from infrastructure.common.errors import ApiError
from infrastructure.common.responses import ResponseTitle

DEFAULT_PAGE = 50
MAX_PAGE = 200


def request_ip(request: Any) -> str | None:
    """The peer address, or the one our own proxies vouch for. Never a client's claim."""
    return trusted_ip(request) if getattr(request, "META", None) else None


def record(
    actor: Any,
    action: str,
    target: Model,
    changes: dict[str, Any] | None = None,
    *,
    request: Any = None,
) -> AuditEntry:
    """Append one entry. ``actor`` may be ``None`` or anonymous for system changes."""
    return AuditEntry.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        target_model=target._meta.label_lower,
        target_id=str(target.pk),
        changes=changes or {},
        ip=request_ip(request),
    )


def entry_payload(entry: AuditEntry) -> dict[str, Any]:
    return {
        "id": str(entry.id),
        "actor_id": str(entry.actor_id) if entry.actor_id is not None else None,
        "action": entry.action,
        "target_model": entry.target_model,
        "target_id": entry.target_id,
        "changes": entry.changes,
        "ip": entry.ip,
        "created_at": entry.created_at.isoformat(),
    }


def _actor_pk(actor_id: str) -> Any:
    """The filter value as the account key's own type, or a 400."""
    field = get_user_model()._meta.pk
    assert field is not None
    try:
        value = field.to_python(actor_id)
        field.run_validators(value)
    except (ValidationError, ValueError, OverflowError):
        raise ApiError("actor_id is not a valid account id.") from None
    return value


def entries(
    viewer: Any,
    *,
    actor_id: str | None = None,
    target_model: str | None = None,
    target_id: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """One page of entries, newest first, and the total that matched. Staff only."""
    if not getattr(viewer, "is_staff", False):
        raise ApiError("Staff only.", status=403, title=ResponseTitle.FORBIDDEN)
    rows = AuditEntry.objects.all()
    if actor_id:
        rows = rows.filter(actor_id=_actor_pk(actor_id))
    if target_model:
        rows = rows.filter(target_model=target_model.lower())
    if target_id:
        rows = rows.filter(target_id=target_id)
    if since:
        rows = rows.filter(created_at__gte=since)
    if until:
        rows = rows.filter(created_at__lt=until)
    page = max(1, min(limit or DEFAULT_PAGE, MAX_PAGE))
    start = max(0, offset)
    return [entry_payload(e) for e in rows[start : start + page]], rows.count()
