"""The audit log over GraphQL: one staff-only query, no mutation."""

from datetime import datetime
from typing import Any

import strawberry
from strawberry.scalars import JSON
from strawberry.types import Info

from apps.audit.services import entries
from infrastructure.common.graph.errors import require_caller, resolver
from infrastructure.common.identity import caller


@strawberry.type
class AuditEntryType:
    id: str
    actor_id: str | None
    action: str
    target_model: str
    target_id: str
    changes: JSON
    ip: str | None
    created_at: str


@strawberry.type
class AuditEntryPage:
    entries: list[AuditEntryType]
    count: int


@strawberry.type
class Query:
    @strawberry.field(description="Audit entries, newest first. Staff only.")
    @resolver
    def audit_entries(
        self,
        info: Info[Any, Any],
        actor_id: str | None = None,
        target_model: str | None = None,
        target_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> AuditEntryPage:
        user = require_caller(caller(info.context.request))
        rows, count = entries(
            user,
            actor_id=actor_id,
            target_model=target_model,
            target_id=target_id,
            since=since,
            until=until,
            limit=limit,
            offset=offset,
        )
        return AuditEntryPage(entries=[AuditEntryType(**row) for row in rows], count=count)
