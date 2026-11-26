"""The audit log over gRPC: one staff-only listing call, nothing that writes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from asgiref.sync import sync_to_async
from django_socio_grpc import generics
from django_socio_grpc.decorators import grpc_action

from apps.audit.grpc.serializers import Entry
from apps.audit.services import entries
from infrastructure.common.errors import ApiError
from infrastructure.common.grpc.errors import action, require_caller
from infrastructure.common.identity import grpc_caller


def _pb2() -> Any:
    from apps.audit.grpc import audit_pb2

    return audit_pb2


def _when(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ApiError(f"Not an ISO-8601 timestamp: {value!r}", status=400) from None


def _entry(row: dict[str, Any]) -> Any:
    return _pb2().Entry(
        id=row["id"],
        actor_id=row["actor_id"] or "",
        action=row["action"],
        target_model=row["target_model"],
        target_id=row["target_id"],
        changes=row["changes"],
        ip=row["ip"] or "",
        created_at=row["created_at"],
    )


class AuditService(generics.GenericService):
    @grpc_action(
        request=[
            {"name": "actor_id", "type": "string"},
            {"name": "target_model", "type": "string"},
            {"name": "target_id", "type": "string"},
            {"name": "since", "type": "string"},
            {"name": "until", "type": "string"},
            {"name": "limit", "type": "int32"},
            {"name": "offset", "type": "int32"},
        ],
        request_name="ListEntriesRequest",
        response=[
            {"name": "entries", "cardinality": "repeated", "type": Entry},
            {"name": "count", "type": "int32"},
        ],
        response_name="EntryList",
    )
    @action
    async def ListEntries(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        rows, count = await sync_to_async(entries)(
            user,
            actor_id=request.actor_id or None,
            target_model=request.target_model or None,
            target_id=request.target_id or None,
            since=_when(request.since),
            until=_when(request.until),
            limit=request.limit or None,
            offset=request.offset or 0,
        )
        return _pb2().EntryList(entries=[_entry(row) for row in rows], count=count)


GRPC_SERVICES = [AuditService]
