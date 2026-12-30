"""Managing API keys over HTTP. A key cannot manage keys: these need a sign-in."""

from typing import Any

from django.http import HttpRequest
from ninja import Router

from apps.apikeys import services
from apps.apikeys.rest.schemas import ApiKeyIn, ApiKeyOut, ApiKeyPatch, NewApiKeyOut, RotateIn

try:  # pragma: no cover - exercised by whichever branch the project installs
    from infrastructure.auth.core.sessions import api_auth
except ImportError:  # pragma: no cover - only in a project without the auth apps
    from ninja.security import django_auth as api_auth  # type: ignore[assignment]

router = Router(auth=api_auth)


@router.get("", response=list[ApiKeyOut], summary="List this account's API keys")
def list_keys(request: HttpRequest) -> list[dict[str, Any]]:
    return services.list_keys(request.user)


@router.post("", response={201: NewApiKeyOut}, summary="Create a scoped API key")
def create_key(request: HttpRequest, payload: ApiKeyIn) -> tuple[int, dict[str, Any]]:
    return 201, services.create_key(
        request.user,
        payload.name,
        payload.scopes,
        payload.expires_in_days,
        allowed_ips=payload.allowed_ips,
        requests_per_hour=payload.requests_per_hour,
    )


@router.patch("/{key_id}", response=ApiKeyOut, summary="Change a live key's name, scopes or limits")
def update_key(request: HttpRequest, key_id: str, payload: ApiKeyPatch) -> dict[str, Any]:
    return services.update_key(request.user, key_id, **payload.dict())


@router.post(
    "/{key_id}/rotate",
    response={201: NewApiKeyOut},
    summary="Replace a key, keeping the old one alive for a grace period",
)
def rotate_key(request: HttpRequest, key_id: str, payload: RotateIn) -> tuple[int, dict[str, Any]]:
    return 201, services.rotate_key(
        request.user, key_id, payload.grace_minutes, payload.expires_in_days
    )


@router.delete("/{key_id}", response={204: None}, summary="Revoke an API key")
def revoke_key(request: HttpRequest, key_id: str) -> tuple[int, None]:
    services.revoke_key(request.user, key_id)
    return 204, None
