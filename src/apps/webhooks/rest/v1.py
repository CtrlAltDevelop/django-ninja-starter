"""Managing webhook endpoints over HTTP. Every decision is in ``services``."""

from typing import Any

from django.http import HttpRequest
from ninja import Router

from apps.webhooks import services
from apps.webhooks.rest.schemas import (
    BulkRedeliverOut,
    DeliveryOut,
    EndpointIn,
    EndpointOut,
    EndpointPatch,
)

try:  # pragma: no cover - exercised by whichever branch the project installs
    from infrastructure.auth.core.sessions import api_auth
except ImportError:  # pragma: no cover - only in a project without the auth apps
    from ninja.security import django_auth as api_auth  # type: ignore[assignment]

router = Router(auth=api_auth)


@router.get("", response=list[EndpointOut], summary="List this account's webhook endpoints")
def list_endpoints(request: HttpRequest) -> list[dict[str, Any]]:
    return services.list_endpoints(request.user)


@router.post("", response={201: EndpointOut}, summary="Register a webhook endpoint")
def create_endpoint(request: HttpRequest, payload: EndpointIn) -> tuple[int, dict[str, Any]]:
    """The answer carries the signing secret; it is not shown again except on rotation."""
    return 201, services.create_endpoint(request.user, payload.url, payload.events)


@router.patch(
    "/{endpoint_id}", response=EndpointOut, summary="Change, pause or resume a webhook endpoint"
)
def update_endpoint(
    request: HttpRequest, endpoint_id: str, payload: EndpointPatch
) -> dict[str, Any]:
    return services.update_endpoint(request.user, endpoint_id, **payload.dict())


@router.delete("/{endpoint_id}", response={204: None}, summary="Delete a webhook endpoint")
def delete_endpoint(request: HttpRequest, endpoint_id: str) -> tuple[int, None]:
    services.delete_endpoint(request.user, endpoint_id)
    return 204, None


@router.post(
    "/{endpoint_id}/rotate-secret", response=EndpointOut, summary="Replace the signing secret"
)
def rotate_secret(request: HttpRequest, endpoint_id: str, grace_minutes: int = 0) -> dict[str, Any]:
    """With `grace_minutes`, deliveries carry a signature from both secrets until it ends."""
    return services.rotate_secret(request.user, endpoint_id, grace_minutes)


@router.get(
    "/{endpoint_id}/deliveries",
    response=list[DeliveryOut],
    summary="Recent deliveries to an endpoint, with every attempt",
)
def list_deliveries(
    request: HttpRequest, endpoint_id: str, limit: int = 50, status: str = "", event: str = ""
) -> list[dict[str, Any]]:
    return services.list_deliveries(request.user, endpoint_id, limit, status=status, event=event)


@router.post(
    "/{endpoint_id}/deliveries/redeliver-failed",
    response={202: BulkRedeliverOut},
    summary="Queue an endpoint's failed deliveries again",
)
def redeliver_failed(request: HttpRequest, endpoint_id: str) -> tuple[int, dict[str, int]]:
    return 202, services.redeliver_failed(request.user, endpoint_id)


@router.post("/{endpoint_id}/ping", response={202: DeliveryOut}, summary="Queue a test event")
def ping(request: HttpRequest, endpoint_id: str) -> tuple[int, dict[str, Any]]:
    return 202, services.ping(request.user, endpoint_id)


@router.post(
    "/{endpoint_id}/deliveries/{delivery_id}/redeliver",
    response={202: DeliveryOut},
    summary="Queue a finished delivery again",
)
def redeliver(
    request: HttpRequest, endpoint_id: str, delivery_id: str
) -> tuple[int, dict[str, Any]]:
    return 202, services.redeliver(request.user, endpoint_id, delivery_id)
