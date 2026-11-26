"""The audit log over HTTP: read-only, staff only. There is no write route."""

from datetime import datetime
from typing import Any

from django.http import HttpRequest
from ninja import Router, Schema

from apps.audit.services import entries

try:  # pragma: no cover - exercised by whichever branch the project installs
    from infrastructure.auth.core.sessions import api_auth
except ImportError:  # pragma: no cover - only in a project without the auth apps
    from ninja.security import django_auth as api_auth  # type: ignore[assignment]

router = Router(auth=api_auth)


class EntryOut(Schema):
    id: str
    actor_id: str | None
    action: str
    target_model: str
    target_id: str
    changes: dict[str, Any]
    ip: str | None
    created_at: str


class EntryPage(Schema):
    entries: list[EntryOut]
    count: int


@router.get("/entries", response=EntryPage, summary="Audit entries, newest first")
def list_entries(
    request: HttpRequest,
    actor_id: str | None = None,
    target_model: str | None = None,
    target_id: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> Any:
    rows, count = entries(
        request.user,
        actor_id=actor_id,
        target_model=target_model,
        target_id=target_id,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )
    return {"entries": rows, "count": count}
