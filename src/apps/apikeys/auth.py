"""The ``auth=`` for an endpoint that accepts an API key.

No endpoint does unless it says so, and saying so names the scope it needs::

    @router.get("/reports", auth=[api_auth, ApiKeyAuth("reports:read")])
"""

from typing import Any

from django.conf import settings
from django.http import HttpRequest
from ninja.errors import HttpError
from ninja.security import APIKeyHeader

from apps.apikeys import services
from infrastructure.common.client_ip import trusted_ip
from infrastructure.common.throttling import guard_rate


class ApiKeyAuth(APIKeyHeader):
    param_name = "X-API-Key"

    def __init__(self, scope: str) -> None:
        super().__init__()
        self.scope = scope

    def authenticate(self, request: HttpRequest, key: str | None) -> Any | None:
        record = services.authenticate(key) if key else None
        if record is None:
            return None
        # A scope the deployment no longer lists stops working for old keys too.
        if self.scope not in record.scopes or self.scope not in settings.API_KEY_SCOPES:
            raise HttpError(403, "This API key does not have the scope this needs.")
        if not services.allows_ip(record, trusted_ip(request)):
            raise HttpError(403, "This API key cannot be used from this address.")
        guard_rate(f"api-key:{record.pk}", record.requests_per_hour, 3600)
        request.user = record.user
        return record.user
