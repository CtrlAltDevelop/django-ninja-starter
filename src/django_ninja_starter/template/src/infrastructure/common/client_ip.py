"""Which address a request came from, and how far that answer can be trusted.

`X-Forwarded-For` is a header: anybody can send one, and only the entries our own
proxies appended mean anything. `DJANGO_TRUSTED_PROXY_COUNT` says how many of
those there are, so the entry to read is counted from the right.
"""

import ipaddress

from django.conf import settings
from django.http import HttpRequest


def _valid(value: str | None) -> str | None:
    """The address, or ``None``: a proxy may send a port or a word, and the column is `inet`."""
    try:
        return str(ipaddress.ip_address((value or "").strip()))
    except ValueError:
        return None


def _vouched(request: HttpRequest, count: int) -> str | None:
    remote = _valid(request.META.get("REMOTE_ADDR"))
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
    if count <= 0 or not forwarded[0]:
        return remote
    return _valid(forwarded[-min(count, len(forwarded))]) or remote


def trusted_ip(request: HttpRequest) -> str | None:
    """An address fit for a decision. With no proxy count set, the socket peer."""
    return _vouched(request, settings.TRUSTED_PROXY_COUNT or 0)


def client_ip(request: HttpRequest) -> str | None:
    """An address for the record. With no proxy count set, whatever the client claims."""
    if settings.TRUSTED_PROXY_COUNT is not None:
        return trusted_ip(request)
    claimed = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",", 1)[0]
    return _valid(claimed) or trusted_ip(request)
