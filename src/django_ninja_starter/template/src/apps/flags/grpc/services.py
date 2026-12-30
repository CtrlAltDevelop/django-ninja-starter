"""Feature flags over gRPC. The caller comes from metadata, as on the other doors.

Protobuf has no null for a scalar, so ``rollout_percentage`` is -1 for "none" in
both directions, and an override is cleared with ``clear`` rather than a null.
"""

from __future__ import annotations

from typing import Any

from asgiref.sync import sync_to_async
from django_socio_grpc import generics
from django_socio_grpc.decorators import grpc_action

from apps.flags import services
from apps.flags.errors import FlagError
from apps.flags.grpc.serializers import EvaluatedFlag, Flag, FlagVariant
from infrastructure.common.errors import ApiError
from infrastructure.common.grpc.errors import action, require_caller
from infrastructure.common.identity import grpc_caller
from infrastructure.common.responses import ResponseTitle

NO_ROLLOUT = -1
TITLES = {
    403: ResponseTitle.FORBIDDEN,
    404: ResponseTitle.NOT_FOUND,
}


def _pb2() -> Any:
    from apps.flags.grpc import flags_pb2

    return flags_pb2


async def _run(call: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return await sync_to_async(call)(*args, **kwargs)
    except FlagError as refusal:
        raise ApiError(
            str(refusal),
            status=refusal.status,
            title=TITLES.get(refusal.status, ResponseTitle.VALIDATION_ERROR),
        ) from None


def _flag(row: dict[str, Any]) -> Any:
    pb2 = _pb2()
    rollout = row["rollout_percentage"]
    return pb2.Flag(
        key=row["key"],
        description=row["description"],
        is_enabled=row["is_enabled"],
        rollout_percentage=NO_ROLLOUT if rollout is None else rollout,
        overrides=[pb2.FlagOverride(**override) for override in row["overrides"]],
        starts_at=row["starts_at"],
        ends_at=row["ends_at"],
        staff_preview=row["staff_preview"],
        variants=[pb2.FlagVariant(name=n, weight=w) for n, w in sorted(row["variants"].items())],
    )


class FlagService(generics.GenericService):
    @grpc_action(
        request=[],
        response=[{"name": "flags", "cardinality": "repeated", "type": EvaluatedFlag}],
        response_name="EvaluatedFlagList",
    )
    @action
    async def MyFlags(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        rows = await _run(services.evaluate_all, user)
        return _pb2().EvaluatedFlagList(flags=[_pb2().EvaluatedFlag(**row) for row in rows])

    @grpc_action(
        request=[],
        response=[{"name": "flags", "cardinality": "repeated", "type": Flag}],
        response_name="FlagList",
    )
    @action
    async def ListFlags(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        rows = await _run(services.list_flags, user)
        return _pb2().FlagList(flags=[_flag(row) for row in rows])

    @grpc_action(
        request=[
            {"name": "key", "type": "string"},
            {"name": "description", "type": "string"},
            {"name": "is_enabled", "type": "bool"},
            {"name": "rollout_percentage", "type": "int32"},
            {"name": "starts_at", "type": "string"},
            {"name": "ends_at", "type": "string"},
            {"name": "staff_preview", "type": "bool"},
            {"name": "variants", "cardinality": "repeated", "type": FlagVariant},
        ],
        request_name="SaveFlagRequest",
        response=[{"name": "flag", "type": Flag}],
        response_name="FlagResult",
    )
    @action
    async def SaveFlag(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        rollout = request.rollout_percentage
        row = await _run(
            services.save_flag,
            user,
            request.key,
            is_enabled=request.is_enabled,
            rollout_percentage=None if rollout == NO_ROLLOUT else rollout,
            description=request.description,
            starts_at=request.starts_at,
            ends_at=request.ends_at,
            staff_preview=request.staff_preview,
            variants={item.name: item.weight for item in request.variants},
        )
        return _pb2().FlagResult(flag=_flag(row))

    @grpc_action(
        request=[{"name": "key", "type": "string"}],
        request_name="DeleteFlagRequest",
        response=[{"name": "deleted", "type": "bool"}],
        response_name="DeleteFlagResult",
    )
    @action
    async def DeleteFlag(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        await _run(services.delete_flag, user, request.key)
        return _pb2().DeleteFlagResult(deleted=True)

    @grpc_action(
        request=[
            {"name": "key", "type": "string"},
            {"name": "user_id", "type": "string"},
            {"name": "enabled", "type": "bool"},
            {"name": "clear", "type": "bool"},
        ],
        request_name="SetOverrideRequest",
        response=[{"name": "flag", "type": Flag}],
        response_name="OverrideResult",
    )
    @action
    async def SetOverride(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        enabled = None if request.clear else request.enabled
        row = await _run(services.set_override, user, request.key, request.user_id, enabled)
        return _pb2().OverrideResult(flag=_flag(row))


GRPC_SERVICES = [FlagService]
