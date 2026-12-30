"""The contract the API key endpoints publish."""

from ninja import Schema

from apps.apikeys.services import DEFAULT_DAYS


class ApiKeyIn(Schema):
    name: str
    scopes: list[str]
    expires_in_days: int = DEFAULT_DAYS
    allowed_ips: list[str] = []
    requests_per_hour: int = 0


class ApiKeyPatch(Schema):
    """Only what is given changes."""

    name: str | None = None
    scopes: list[str] | None = None
    allowed_ips: list[str] | None = None
    requests_per_hour: int | None = None


class RotateIn(Schema):
    grace_minutes: int = 0
    expires_in_days: int = DEFAULT_DAYS


class ApiKeyOut(Schema):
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


class NewApiKeyOut(ApiKeyOut):
    """``key`` is shown this once; only its hash is kept."""

    key: str
