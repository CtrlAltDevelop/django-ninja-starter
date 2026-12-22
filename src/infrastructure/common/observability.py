"""A request ID on every request, and log lines that can be read by a machine.

The ID comes from ``X-Request-ID`` when a proxy already set a sensible one, and
is made up otherwise. It is sent back on the response and stamped on every log
record written while the request is being served. WebSocket and gRPC calls do
not pass through Django middleware and have none.
"""

import json
import logging
import re
import time
import uuid
from collections.abc import Callable
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any

from asgiref.sync import iscoroutinefunction
from django.http import HttpRequest, HttpResponse
from django.utils.decorators import sync_and_async_middleware

HEADER = "X-Request-ID"
# Short and printable only: the value is echoed into a header and into every log line.
VALID_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
ACCESS_FIELDS = ("method", "path", "status", "duration_ms")
# Control characters and the Unicode line breaks. A tab cannot end a line.
CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028\u2029]")

request_id_var: ContextVar[str] = ContextVar("request_id", default="")
access_logger = logging.getLogger("infrastructure.request")


TOKEN_PARAMETER = re.compile(r"([?&]token=)[^&\s\"]+")


class RedactTokenFilter(logging.Filter):
    """Blank ``token=`` in a server's own request lines, which keep the query string."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                TOKEN_PARAMETER.sub(r"\1[redacted]", a) if isinstance(a, str) else a
                for a in record.args
            )
        return True


def redact_access_logs() -> None:
    """Attach to uvicorn's loggers: HTTP lines go to one, WebSocket lines to the other."""
    for name in ("uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactTokenFilter) for f in logger.filters):
            logger.addFilter(RedactTokenFilter())


class RequestIdFilter(logging.Filter):
    """Put ``record.request_id`` on every record, ``""`` outside a request."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", ""):
            # `django.request` logs after the middleware has unwound, but it
            # hands over the request.
            request = getattr(record, "request", None)
            record.request_id = request_id_var.get() or getattr(request, "request_id", "")
        return True


def _escaped(text: str) -> str:
    return CONTROL.sub(lambda found: found[0].encode("unicode_escape").decode(), text)


class TextFormatter(logging.Formatter):
    """One line per record: much of what gets logged came from a client.

    A traceback keeps its lines, indented so none of them can pass for a record.
    """

    def formatMessage(self, record: logging.LogRecord) -> str:
        return _escaped(super().formatMessage(record))

    def formatException(self, ei: Any) -> str:
        return self._indented(super().formatException(ei))

    def formatStack(self, stack_info: str) -> str:
        return self._indented(super().formatStack(stack_info))

    @staticmethod
    def _indented(block: str) -> str:
        return "\n".join(f"  {_escaped(line)}" for line in block.splitlines())


class JsonFormatter(logging.Formatter):
    """One JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        body: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", ""),
        }
        body.update({k: getattr(record, k) for k in ACCESS_FIELDS if hasattr(record, k)})
        if record.exc_info:
            body["exception"] = self.formatException(record.exc_info)
        return json.dumps(body, default=str)


def _begin(request: HttpRequest) -> tuple[Token[str], float]:
    sent = request.headers.get(HEADER, "")
    request_id = sent if VALID_ID.fullmatch(sent) else uuid.uuid4().hex
    request.request_id = request_id
    return request_id_var.set(request_id), time.monotonic()


def _finish(request: HttpRequest, response: HttpResponse, started: float) -> HttpResponse:
    response[HEADER] = request.request_id
    duration_ms = round((time.monotonic() - started) * 1000, 1)
    # The path only: a query string can carry a token.
    access_logger.info(
        "%s %s %s",
        request.method,
        request.path,
        response.status_code,
        extra={
            "method": request.method,
            "path": request.path,
            "status": response.status_code,
            "duration_ms": duration_ms,
        },
    )
    return response


@sync_and_async_middleware
def request_id_middleware(get_response: Callable[..., Any]) -> Callable[..., Any]:
    if iscoroutinefunction(get_response):

        async def async_middleware(request: HttpRequest) -> HttpResponse:
            token, started = _begin(request)
            try:
                return _finish(request, await get_response(request), started)
            finally:
                request_id_var.reset(token)

        return async_middleware

    def middleware(request: HttpRequest) -> HttpResponse:
        token, started = _begin(request)
        try:
            return _finish(request, get_response(request), started)
        finally:
            request_id_var.reset(token)

    return middleware
