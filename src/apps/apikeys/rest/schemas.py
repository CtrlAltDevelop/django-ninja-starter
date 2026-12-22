"""The contract the API key endpoints publish."""

from ninja import Schema

from apps.apikeys.services import DEFAULT_DAYS


class ApiKeyIn(Schema):
    name: str
    scopes: list[str]
    expires_in_days: int = DEFAULT_DAYS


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


class NewApiKeyOut(ApiKeyOut):
    """``key`` is shown this once; only its hash is kept."""

    key: str
