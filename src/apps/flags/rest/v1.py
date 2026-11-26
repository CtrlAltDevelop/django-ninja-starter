"""Feature flags over HTTP.

``GET /flags/me`` is every flag evaluated for the caller. Everything else is
staff-only, and refuses anybody else with a 403.
"""

from typing import Any

from django.http import HttpRequest
from ninja import Router
from ninja.errors import HttpError

from apps.flags import services
from apps.flags.errors import FlagError
from apps.flags.rest.schemas import DeletedOut, EvaluatedFlagOut, FlagIn, FlagOut, OverrideIn

try:  # pragma: no cover - exercised by whichever branch the project installs
    from infrastructure.auth.core.sessions import api_auth
except ImportError:  # pragma: no cover - only in a project without the auth apps
    from ninja.security import django_auth as api_auth  # type: ignore[assignment]

router = Router(auth=api_auth)


def _run(call: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return call(*args, **kwargs)
    except FlagError as refusal:
        raise HttpError(refusal.status, str(refusal)) from None


@router.get("/me", response=list[EvaluatedFlagOut], summary="Every flag, evaluated for you")
def my_flags(request: HttpRequest) -> Any:
    return services.evaluate_all(request.user)


@router.get("/", response=list[FlagOut], summary="Every flag (staff)")
def list_flags(request: HttpRequest) -> Any:
    return _run(services.list_flags, request.user)


@router.get("/{key}", response=FlagOut, summary="One flag (staff)")
def get_flag(request: HttpRequest, key: str) -> Any:
    return _run(services.get_flag, request.user, key)


@router.put("/{key}", response=FlagOut, summary="Create or replace a flag (staff)")
def save_flag(request: HttpRequest, key: str, payload: FlagIn) -> Any:
    return _run(services.save_flag, request.user, key, **payload.dict())


@router.delete("/{key}", response=DeletedOut, summary="Delete a flag (staff)")
def delete_flag(request: HttpRequest, key: str) -> Any:
    _run(services.delete_flag, request.user, key)
    return {"deleted": True}


@router.put(
    "/{key}/overrides/{user_id}", response=FlagOut, summary="Pin a flag for one account (staff)"
)
def set_override(request: HttpRequest, key: str, user_id: str, payload: OverrideIn) -> Any:
    return _run(services.set_override, request.user, key, user_id, payload.enabled)
