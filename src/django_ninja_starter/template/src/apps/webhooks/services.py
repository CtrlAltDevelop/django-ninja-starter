"""Every webhook decision, shared by REST, GraphQL, gRPC and the delivery command.

Code with something to say calls :func:`emit`; that only writes rows. The
sending happens in ``manage.py webhooks_deliver``, which a scheduler runs, the
same way ``support_prune`` and ``notifications_prune`` are run.
"""

import hashlib
import hmac
import http.client
import ipaddress
import json
import re
import secrets
import socket
import ssl
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from functools import partial
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.webhooks.models import Delivery, DeliveryAttempt, DeliveryStatus, Endpoint
from infrastructure.common.errors import ApiError
from infrastructure.common.responses import ResponseTitle
from infrastructure.common.throttling import guard_rate

SIGNATURE_HEADER = "X-Webhook-Signature"
EVENT_HEADER = "X-Webhook-Event"
PING_EVENT = "ping"
EVENT_PATTERN = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")
MAX_EVENTS = 50
MAX_ERROR_LENGTH = 2000
MAX_URL_LENGTH = 2000
#: IPv6 ranges that carry an IPv4 address inside them, which `is_global` does not look at.
NAT64 = ipaddress.ip_network("64:ff9b::/96")


class UnsafeTarget(ValueError):
    """The URL resolves somewhere this server must never be made to call."""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if ip in NAT64:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        ip = embedded or ip
    return ip.is_global and not ip.is_multicast


def assert_public_target(url: str) -> list[str]:
    """Refuse anything but https to a host whose every address is public.

    Checked at registration and again right before every send, because DNS can
    change between the two. Returns the addresses it approved: the send connects
    to one of those and never resolves the name a second time.
    """
    if any(char <= " " or char == "\x7f" for char in url):
        raise UnsafeTarget("Webhook URLs must not contain spaces or control characters.")
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError as error:
        raise UnsafeTarget("That is not a valid URL.") from error
    if parts.scheme != "https" or not host:
        raise UnsafeTarget("Webhook URLs must be https.")
    if parts.username is not None or parts.password is not None:
        raise UnsafeTarget("Webhook URLs must not carry credentials.")
    try:
        infos = socket.getaddrinfo(host, port or 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as error:
        raise UnsafeTarget(f"Cannot resolve {host}.") from error
    addresses = list(dict.fromkeys(str(info[4][0]) for info in infos))
    if not addresses or not all(_is_public(address) for address in addresses):
        raise UnsafeTarget(f"{host} resolves to a private or reserved address.")
    return addresses


def sign(secret: str, timestamp: int, body: bytes) -> str:
    """HMAC-SHA256 over ``"{timestamp}." + body``, as the header value carries it."""
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={digest.hexdigest()}"


def _not_found() -> ApiError:
    return ApiError("No such webhook endpoint.", status=404, title=ResponseTitle.NOT_FOUND)


def _clean_events(events: list[str]) -> list[str]:
    cleaned = sorted({event.strip() for event in events})
    if not cleaned or len(cleaned) > MAX_EVENTS:
        raise ApiError(f"Subscribe to between 1 and {MAX_EVENTS} event types.")
    bad = [event for event in cleaned if not EVENT_PATTERN.fullmatch(event)]
    if bad:
        raise ApiError(f"Invalid event types: {', '.join(bad)}.")
    return cleaned


def endpoint_data(endpoint: Endpoint, *, with_secret: bool = False) -> dict[str, Any]:
    return {
        "id": str(endpoint.id),
        "url": endpoint.url,
        "events": list(endpoint.events),
        "is_active": endpoint.is_active,
        "consecutive_failures": endpoint.consecutive_failures,
        "created_at": endpoint.created_at.isoformat(),
        "secret": endpoint.secret if with_secret else "",
    }


def delivery_data(delivery: Delivery) -> dict[str, Any]:
    return {
        "id": str(delivery.id),
        "event": delivery.event,
        "status": str(delivery.status),
        "attempts": delivery.attempts,
        "next_attempt_at": (
            delivery.next_attempt_at.isoformat() if delivery.next_attempt_at else ""
        ),
        "created_at": delivery.created_at.isoformat(),
        "attempt_log": [
            {
                "number": attempt.number,
                "status_code": attempt.status_code or 0,
                "error": attempt.error,
                "duration_ms": attempt.duration_ms,
                "created_at": attempt.created_at.isoformat(),
            }
            for attempt in delivery.attempt_log.all()
        ],
    }


def _owned(user: Any, endpoint_id: str | UUID) -> Endpoint:
    try:
        return Endpoint.objects.get(id=UUID(str(endpoint_id)), owner=user)
    except (Endpoint.DoesNotExist, ValueError):
        raise _not_found() from None


def list_endpoints(user: Any) -> list[dict[str, Any]]:
    return [endpoint_data(endpoint) for endpoint in Endpoint.objects.filter(owner=user)]


def _check_url(url: str) -> None:
    if len(url) > MAX_URL_LENGTH:
        raise ApiError(f"Webhook URLs are limited to {MAX_URL_LENGTH} characters.")
    try:
        assert_public_target(url)
    except UnsafeTarget as error:
        raise ApiError(str(error)) from None


def create_endpoint(user: Any, url: str, events: list[str]) -> dict[str, Any]:
    """Register an endpoint; the secret is shown in this answer and on rotation only."""
    _check_url(url)
    endpoint = Endpoint.objects.create(
        owner=user, url=url, events=_clean_events(events), secret=secrets.token_hex(32)
    )
    return endpoint_data(endpoint, with_secret=True)


def update_endpoint(
    user: Any,
    endpoint_id: str | UUID,
    *,
    url: str | None = None,
    events: list[str] | None = None,
    is_active: bool | None = None,
) -> dict[str, Any]:
    """Change what was given. ``is_active=False`` pauses: queued deliveries wait.

    Switching an endpoint back on also clears its failure count.
    """
    endpoint = _owned(user, endpoint_id)
    changes: dict[str, Any] = {}
    if url is not None:
        _check_url(url)
        changes["url"] = url
    if events is not None:
        changes["events"] = _clean_events(events)
    if is_active is not None:
        changes["is_active"] = is_active
        if is_active:
            changes["consecutive_failures"] = 0
    if not changes:
        raise ApiError("Supply at least one field to update.")
    for field, value in changes.items():
        setattr(endpoint, field, value)
    endpoint.save(update_fields=list(changes))
    return endpoint_data(endpoint)


def delete_endpoint(user: Any, endpoint_id: str | UUID) -> None:
    _owned(user, endpoint_id).delete()


def rotate_secret(user: Any, endpoint_id: str | UUID) -> dict[str, Any]:
    endpoint = _owned(user, endpoint_id)
    endpoint.secret = secrets.token_hex(32)
    endpoint.save(update_fields=["secret"])
    return endpoint_data(endpoint, with_secret=True)


def list_deliveries(user: Any, endpoint_id: str | UUID, limit: int = 50) -> list[dict[str, Any]]:
    endpoint = _owned(user, endpoint_id)
    rows = endpoint.deliveries.prefetch_related("attempt_log")[: max(1, min(limit, 200))]
    return [delivery_data(delivery) for delivery in rows]


def emit(user: Any, event: str, payload: dict[str, Any]) -> list[Delivery]:
    """Queue ``event`` for every active endpoint of ``user`` subscribed to it."""
    now = timezone.now()
    endpoints = Endpoint.objects.filter(owner=user, is_active=True)
    return [
        Delivery.objects.create(
            endpoint=endpoint, event=event, payload=payload, next_attempt_at=now
        )
        for endpoint in endpoints
        if event in endpoint.events
    ]


def _require_active(endpoint: Endpoint) -> None:
    if not endpoint.is_active:
        raise ApiError("This endpoint is inactive.", status=409)


def _guard_manual_send(user: Any) -> None:
    """Cap what one account can push into the delivery queue everybody shares.

    Here rather than on a route: gRPC has no throttle and GraphQL counts requests.
    """
    guard_rate(f"webhook-send:{user.pk}", settings.WEBHOOKS_MANUAL_SENDS_PER_HOUR, 3600)


def ping(user: Any, endpoint_id: str | UUID) -> dict[str, Any]:
    """Queue a test event for one endpoint, whatever it subscribes to."""
    endpoint = _owned(user, endpoint_id)
    _require_active(endpoint)
    _guard_manual_send(user)
    delivery = Delivery.objects.create(
        endpoint=endpoint, event=PING_EVENT, payload={}, next_attempt_at=timezone.now()
    )
    return delivery_data(delivery)


def redeliver(user: Any, endpoint_id: str | UUID, delivery_id: str | UUID) -> dict[str, Any]:
    """Queue a finished delivery again, keeping its id so a receiver can spot the repeat.

    Sending stays with ``webhooks_deliver``, so the address is checked again as
    for any delivery. One that had used up its attempts gets one more.
    """
    endpoint = _owned(user, endpoint_id)
    _require_active(endpoint)
    _guard_manual_send(user)
    with transaction.atomic():
        try:
            delivery = endpoint.deliveries.select_for_update().get(id=UUID(str(delivery_id)))
        except (Delivery.DoesNotExist, ValueError):
            raise ApiError("No such delivery.", status=404, title=ResponseTitle.NOT_FOUND) from None
        if delivery.status == DeliveryStatus.PENDING:
            raise ApiError("This delivery is already waiting to be sent.", status=409)
        delivery.status, delivery.next_attempt_at = DeliveryStatus.PENDING, timezone.now()
        delivery.save(update_fields=["status", "next_attempt_at"])
    return delivery_data(delivery)


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect would be a second, unchecked target, so it is a failure instead."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class _PinnedConnection(http.client.HTTPSConnection):
    """Dials an already approved address; TLS still verifies the certificate for the name."""

    def __init__(self, host: str, *, addresses: list[str], **kwargs: Any) -> None:
        super().__init__(host, **kwargs)
        self._addresses = addresses
        # `http.client` opens its socket through this hook.
        self._create_connection = self._dial

    def _dial(self, address: tuple[str, int], *args: Any) -> socket.socket:
        refused: OSError = OSError("No address to connect to.")
        for approved in self._addresses:
            try:
                return socket.create_connection((approved, address[1]), *args)
            except OSError as error:
                refused = error
        raise refused


class _PinnedHandler(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(
            partial(_PinnedConnection, addresses=req.pinned_addresses),  # type: ignore[attr-defined]
            req,
            context=ssl.create_default_context(),
        )


# No proxy: a proxy would resolve the name itself, past the check.
_opener = urllib.request.build_opener(_NoRedirects, _PinnedHandler, urllib.request.ProxyHandler({}))


def _send(endpoint: Endpoint, delivery: Delivery) -> tuple[int | None, str]:
    """POST once. Returns the status code (None if none came back) and an error."""
    try:
        addresses = assert_public_target(endpoint.url)
    except UnsafeTarget as error:
        return None, str(error)
    body = json.dumps(
        {"id": str(delivery.id), "event": delivery.event, "data": delivery.payload},
        default=str,
    ).encode()
    timestamp = int(time.time())
    request = urllib.request.Request(
        endpoint.url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": "django-ninja-starter-webhooks",
            EVENT_HEADER: delivery.event,
            SIGNATURE_HEADER: sign(endpoint.secret, timestamp, body),
        },
    )
    request.pinned_addresses = addresses  # type: ignore[attr-defined]
    try:
        with _opener.open(request, timeout=settings.WEBHOOKS_TIMEOUT_SECONDS) as response:
            return response.status, ""
    except urllib.error.HTTPError as error:
        return error.code, f"HTTP {error.code}"
    except (OSError, http.client.HTTPException, ValueError) as error:
        # A receiver that answers with something other than HTTP is a failed try too.
        return None, f"{type(error).__name__}: {error}"


def backoff(attempts: int) -> timedelta:
    """Wait after the ``attempts``-th failure: base, 2x base, 4x base, ..."""
    return timedelta(seconds=settings.WEBHOOKS_BACKOFF_SECONDS * 2 ** (attempts - 1))


def attempt(delivery: Delivery) -> Delivery:
    """Try one delivery once, record the try, and schedule the next or give up.

    The request goes out with no transaction open; only the recording takes one.
    """
    started = time.monotonic()
    status_code, error = _send(delivery.endpoint, delivery)
    duration_ms = int((time.monotonic() - started) * 1000)
    with transaction.atomic():
        # The endpoint may have been deleted while we were waiting on it.
        if not Delivery.objects.select_for_update().filter(pk=delivery.pk).exists():
            return delivery
        _record(delivery, status_code, error, duration_ms)
    return delivery


def _record(delivery: Delivery, status_code: int | None, error: str, duration_ms: int) -> None:
    delivery.attempts += 1
    DeliveryAttempt.objects.create(
        delivery=delivery,
        number=delivery.attempts,
        status_code=status_code,
        error=error[:MAX_ERROR_LENGTH],
        duration_ms=duration_ms,
    )
    if status_code is not None and 200 <= status_code < 300:
        delivery.status, delivery.next_attempt_at = DeliveryStatus.SUCCEEDED, None
    elif delivery.attempts >= settings.WEBHOOKS_MAX_ATTEMPTS:
        delivery.status, delivery.next_attempt_at = DeliveryStatus.FAILED, None
    else:
        delivery.next_attempt_at = timezone.now() + backoff(delivery.attempts)
    delivery.save(update_fields=["status", "attempts", "next_attempt_at"])
    _count_failures(delivery.endpoint_id, delivery.status == DeliveryStatus.SUCCEEDED)


def _count_failures(endpoint_id: UUID, succeeded: bool) -> None:
    """Keep the run of failures, and switch the endpoint off if it grows too long."""
    endpoint = Endpoint.objects.filter(pk=endpoint_id)
    if succeeded:
        endpoint.update(consecutive_failures=0)
        return
    endpoint.update(consecutive_failures=F("consecutive_failures") + 1)
    threshold = settings.WEBHOOKS_DISABLE_AFTER_FAILURES
    if threshold > 0:
        endpoint.filter(consecutive_failures__gte=threshold).update(is_active=False)


def _claim(delivery_id: UUID, cutoff: datetime) -> Delivery | None:
    """Take one due delivery so no other worker sends it too.

    One conditional update, so it commits at once. Pushing ``next_attempt_at`` out
    is the claim: a worker that dies leaves the delivery due again after the lease.
    """
    lease = timedelta(seconds=max(300, settings.WEBHOOKS_TIMEOUT_SECONDS * 10))
    claimed = Delivery.objects.filter(
        id=delivery_id,
        status=DeliveryStatus.PENDING,
        next_attempt_at__lte=cutoff,
        endpoint__is_active=True,
    ).update(next_attempt_at=timezone.now() + lease)
    if not claimed:
        return None
    return Delivery.objects.select_related("endpoint").filter(id=delivery_id).first()


def deliver_due(now: datetime | None = None, limit: int = 100) -> int:
    """Attempt every pending delivery whose time has come. Returns how many."""
    cutoff = now or timezone.now()
    due = Delivery.objects.filter(
        status=DeliveryStatus.PENDING,
        next_attempt_at__lte=cutoff,
        endpoint__is_active=True,
    ).order_by("next_attempt_at")
    done = 0
    for delivery_id in list(due.values_list("id", flat=True)[:limit]):
        delivery = _claim(delivery_id, cutoff)
        if delivery is not None:
            attempt(delivery)
            done += 1
    return done
