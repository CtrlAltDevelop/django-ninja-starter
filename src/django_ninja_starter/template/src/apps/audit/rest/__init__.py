"""The HTTP transport for the audit app."""

from apps.audit.rest.v1 import router

__all__ = ["router"]
