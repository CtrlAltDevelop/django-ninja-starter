"""Managing API keys over gRPC, mirroring the REST endpoints one for one."""

from typing import Any

from asgiref.sync import sync_to_async
from django_socio_grpc import generics
from django_socio_grpc.decorators import grpc_action

from apps.apikeys import services
from apps.apikeys.grpc.serializers import ApiKey
from infrastructure.common.grpc.errors import action, require_caller
from infrastructure.common.identity import grpc_caller


def _pb2() -> Any:
    from apps.apikeys.grpc import apikeys_pb2

    return apikeys_pb2


class ApiKeyService(generics.GenericService):
    """The same calls the REST router publishes under `/api-keys`."""

    @grpc_action(
        request=[],
        response=[{"name": "keys", "cardinality": "repeated", "type": ApiKey}],
        response_name="ApiKeyList",
    )
    @action
    async def List(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        rows = await sync_to_async(services.list_keys)(user)
        return _pb2().ApiKeyList(keys=[_pb2().ApiKey(**row) for row in rows])

    @grpc_action(
        request=[
            {"name": "name", "type": "string"},
            {"name": "scopes", "cardinality": "repeated", "type": "string"},
            {"name": "expires_in_days", "type": "int32"},
            {"name": "allowed_ips", "cardinality": "repeated", "type": "string"},
            {"name": "requests_per_hour", "type": "int32"},
        ],
        request_name="CreateRequest",
        response=[{"name": "api_key", "type": ApiKey}, {"name": "key", "type": "string"}],
        response_name="NewApiKey",
    )
    @action
    async def Create(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        row = await sync_to_async(services.create_key)(
            user,
            request.name,
            list(request.scopes),
            # proto3 sends 0 for a number that was never set.
            request.expires_in_days or services.DEFAULT_DAYS,
            allowed_ips=list(request.allowed_ips),
            requests_per_hour=request.requests_per_hour,
        )
        key = row.pop("key")
        return _pb2().NewApiKey(api_key=_pb2().ApiKey(**row), key=key)

    @grpc_action(
        request=[
            {"name": "key_id", "type": "string"},
            {"name": "name", "type": "string"},
            {"name": "scopes", "cardinality": "repeated", "type": "string"},
            {"name": "allowed_ips", "cardinality": "repeated", "type": "string"},
            {"name": "any_ip", "type": "bool"},
            {"name": "requests_per_hour", "cardinality": "optional", "type": "int32"},
        ],
        request_name="UpdateRequest",
        response=[{"name": "api_key", "type": ApiKey}],
        response_name="UpdatedApiKey",
    )
    @action
    async def Update(self, request: Any, context: Any) -> Any:
        """An empty field stays as it is; `any_ip` is what empties the address list."""
        user = require_caller(await grpc_caller(context))
        row = await sync_to_async(services.update_key)(
            user,
            request.key_id,
            name=request.name or None,
            scopes=list(request.scopes) or None,
            allowed_ips=[] if request.any_ip else list(request.allowed_ips) or None,
            requests_per_hour=(
                request.requests_per_hour if request.HasField("requests_per_hour") else None
            ),
        )
        return _pb2().UpdatedApiKey(api_key=_pb2().ApiKey(**row))

    @grpc_action(
        request=[
            {"name": "key_id", "type": "string"},
            {"name": "grace_minutes", "type": "int32"},
            {"name": "expires_in_days", "type": "int32"},
        ],
        request_name="RotateRequest",
        response=[{"name": "api_key", "type": ApiKey}, {"name": "key", "type": "string"}],
        response_name="NewApiKey",
    )
    @action
    async def Rotate(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        row = await sync_to_async(services.rotate_key)(
            user,
            request.key_id,
            request.grace_minutes,
            request.expires_in_days or services.DEFAULT_DAYS,
        )
        key = row.pop("key")
        return _pb2().NewApiKey(api_key=_pb2().ApiKey(**row), key=key)

    @grpc_action(
        request=[{"name": "key_id", "type": "string"}],
        request_name="RevokeRequest",
        response=[{"name": "revoked", "type": "bool"}],
        response_name="RevokeResult",
    )
    @action
    async def Revoke(self, request: Any, context: Any) -> Any:
        user = require_caller(await grpc_caller(context))
        await sync_to_async(services.revoke_key)(user, request.key_id)
        return _pb2().RevokeResult(revoked=True)


GRPC_SERVICES = [ApiKeyService]
