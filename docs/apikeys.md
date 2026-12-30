# API keys

`DJANGO_APIKEYS_ENABLED=true` lets an account create keys for scripts and services. A key is
shown once when it is made; only its SHA-256 hash is stored. It expires (90 days unless
`expires_in_days` says otherwise, 365 at most), can be revoked, and is revoked with every other
credential when the password changes. Signing out does not revoke it.

Keys are managed over REST, GraphQL and gRPC with a normal sign-in; a key itself is accepted only
by REST endpoints that declare it.

## Limits on one key

`allowed_ips` (addresses or CIDR ranges, 50 at most) refuses the key from anywhere else with a 403.
The address is the socket's peer; behind a proxy set `DJANGO_TRUSTED_PROXY_COUNT`, or every caller
looks like the proxy. `requests_per_hour` answers 429 once the key has been used that often in an
hour; the count lives in the default cache, so set `DJANGO_CACHE_URL` when several workers must share it.

`PATCH /api-keys/{id}` (GraphQL `updateApiKey`, gRPC `Update`) changes the name, the scopes or either
limit of a live key without replacing it. Over gRPC an empty list leaves the addresses alone and
`any_ip` clears them. Rotating keeps both limits.

`manage.py apikeys_expiring --days 7` mails the owner of each key that expires within that many
days, once a key. Schedule it daily.

## Routes

<!-- generated:routes -->
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/api-keys` | Bearer | List this account's API keys |
| `POST` | `/api/v1/api-keys` | Bearer | Create a scoped API key |
| `DELETE` | `/api/v1/api-keys/{key_id}` | Bearer | Revoke an API key |
| `PATCH` | `/api/v1/api-keys/{key_id}` | Bearer | Change a live key's name, scopes or limits |
| `POST` | `/api/v1/api-keys/{key_id}/rotate` | Bearer | Replace a key, keeping the old one alive for a grace period |
<!-- /generated:routes -->

## Models

<!-- generated:models -->
#### `ApiKey`

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | primary key, not editable |
| `user` | ForeignKey | → `accounts.User` |
| `name` | Char |  |
| `prefix` | Char |  |
| `key_hash` | Char | unique, not editable |
| `scopes` | JSON |  |
| `allowed_ips` | JSON |  |
| `requests_per_hour` | PositiveInteger |  |
| `expires_at` | DateTime |  |
| `expiry_warned_at` | DateTime | not editable, nullable |
| `revoked_at` | DateTime | nullable |
| `last_used_at` | DateTime | nullable |
| `created_at` | DateTime | not editable |
<!-- /generated:models -->

## Admin

<!-- generated:admin -->
| Model | Editable | Actions | Columns |
| --- | --- | --- | --- |
| `ApiKey` | No — read-only | — | `name`, `prefix`, `user`, `expires_at`, `revoked_at`, `last_used_at` |
<!-- /generated:admin -->

## Setup

<!-- generated:settings -->
| Environment variable | Required | Purpose |
| --- | --- | --- |
| `DJANGO_APIKEYS_ENABLED` | **Yes** | whether this deployment issues API keys at all. |
| `DJANGO_API_KEY_SCOPES` | Optional | the scopes a key may be given; none can be created while empty. |
<!-- /generated:settings -->

## Usage

A key opens nothing until an endpoint asks for it, naming a scope:

```python
from apps.apikeys.auth import ApiKeyAuth
from infrastructure.auth.core.sessions import api_auth


@router.get("/reports", auth=[api_auth, ApiKeyAuth("reports:read")])
def reports(request): ...
```

List the scope in `DJANGO_API_KEY_SCOPES`. No key can be created with any other, and removing a
scope from the list stops it working on keys already issued. Callers send `X-API-Key: <key>`.
Managing keys, like every endpoint that does not declare `ApiKeyAuth`, still needs a sign-in.

## Rotating a key

`POST /api-keys/{id}/rotate` with `grace_minutes` (0 to 10080) and `expires_in_days` issues a
replacement with the same name and scopes (GraphQL `rotateApiKey`, gRPC `Rotate`). The old key
stops working after the grace period.
