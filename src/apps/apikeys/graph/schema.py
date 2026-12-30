"""The API key GraphQL fields, mirroring the REST endpoints one for one."""

from typing import Any

import strawberry
from strawberry.types import Info

from apps.apikeys import services
from infrastructure.common.graph.errors import require_caller, resolver
from infrastructure.common.identity import caller


@strawberry.type
class ApiKeyType:
    id: str
    name: str
    prefix: str
    scopes: list[str]
    created_at: str
    expires_at: str
    revoked_at: str
    last_used_at: str
    allowed_ips: list[str]
    requests_per_hour: int


@strawberry.type
class NewApiKeyType(ApiKeyType):
    key: str


def _caller(info: Info[Any, Any]) -> Any:
    return require_caller(caller(info.context.request))


@strawberry.type
class Query:
    @strawberry.field(description="This account's API keys.")
    @resolver
    def api_keys(self, info: Info[Any, Any]) -> list[ApiKeyType]:
        return [ApiKeyType(**row) for row in services.list_keys(_caller(info))]


@strawberry.type
class Mutation:
    @strawberry.mutation(description="Create a scoped key. The key is only ever shown here.")
    @resolver
    def create_api_key(
        self,
        info: Info[Any, Any],
        name: str,
        scopes: list[str],
        expires_in_days: int = services.DEFAULT_DAYS,
        allowed_ips: list[str] | None = None,
        requests_per_hour: int = 0,
    ) -> NewApiKeyType:
        row = services.create_key(
            _caller(info),
            name,
            scopes,
            expires_in_days,
            allowed_ips=allowed_ips or [],
            requests_per_hour=requests_per_hour,
        )
        return NewApiKeyType(**row)

    @strawberry.mutation(description="Change a live key's name, scopes or limits.")
    @resolver
    def update_api_key(
        self,
        info: Info[Any, Any],
        key_id: str,
        name: str | None = None,
        scopes: list[str] | None = None,
        allowed_ips: list[str] | None = None,
        requests_per_hour: int | None = None,
    ) -> ApiKeyType:
        row = services.update_key(
            _caller(info),
            key_id,
            name=name,
            scopes=scopes,
            allowed_ips=allowed_ips,
            requests_per_hour=requests_per_hour,
        )
        return ApiKeyType(**row)

    @strawberry.mutation(description="Replace a key. The old one lasts for the grace period.")
    @resolver
    def rotate_api_key(
        self,
        info: Info[Any, Any],
        key_id: str,
        grace_minutes: int = 0,
        expires_in_days: int = services.DEFAULT_DAYS,
    ) -> NewApiKeyType:
        row = services.rotate_key(_caller(info), key_id, grace_minutes, expires_in_days)
        return NewApiKeyType(**row)

    @strawberry.mutation(description="Revoke an API key.")
    @resolver
    def revoke_api_key(self, info: Info[Any, Any], key_id: str) -> bool:
        services.revoke_key(_caller(info), key_id)
        return True
