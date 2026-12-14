"""Let the browser origins a deployment names call the API. Nobody else.

Off while ``CORS_ALLOWED_ORIGINS`` is empty. Origins match exactly: no wildcard
and no suffix matching, so there is nothing to get subtly wrong.
"""

from collections.abc import Callable
from typing import Any

from asgiref.sync import iscoroutinefunction
from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils.cache import patch_vary_headers
from django.utils.decorators import sync_and_async_middleware

METHODS = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
REQUEST_HEADERS = "Authorization, Content-Type, X-API-Key, X-CSRFToken, X-Request-ID"
PREFLIGHT_SECONDS = "600"


def _is_preflight(request: HttpRequest) -> bool:
    return request.method == "OPTIONS" and "Access-Control-Request-Method" in request.headers


def _allowed(request: HttpRequest) -> bool:
    return request.headers.get("Origin", "") in settings.CORS_ALLOWED_ORIGINS


def _decorate(request: HttpRequest, response: HttpResponse) -> HttpResponse:
    if not settings.CORS_ALLOWED_ORIGINS:
        return response
    # A cache must not hand one origin's answer to another.
    patch_vary_headers(response, ["Origin"])
    if not _allowed(request):
        return response
    response["Access-Control-Allow-Origin"] = request.headers["Origin"]
    if settings.CORS_ALLOW_CREDENTIALS:
        response["Access-Control-Allow-Credentials"] = "true"
    if _is_preflight(request):
        response["Access-Control-Allow-Methods"] = METHODS
        response["Access-Control-Allow-Headers"] = REQUEST_HEADERS
        response["Access-Control-Max-Age"] = PREFLIGHT_SECONDS
    else:
        response["Access-Control-Expose-Headers"] = "X-Request-ID"
    return response


@sync_and_async_middleware
def cors_middleware(get_response: Callable[..., Any]) -> Callable[..., Any]:
    if iscoroutinefunction(get_response):

        async def async_middleware(request: HttpRequest) -> HttpResponse:
            if _is_preflight(request) and _allowed(request):
                return _decorate(request, HttpResponse(status=204))
            return _decorate(request, await get_response(request))

        return async_middleware

    def middleware(request: HttpRequest) -> HttpResponse:
        if _is_preflight(request) and _allowed(request):
            return _decorate(request, HttpResponse(status=204))
        return _decorate(request, get_response(request))

    return middleware
