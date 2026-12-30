# Webhooks

`DJANGO_WEBHOOKS_ENABLED=true` installs outgoing webhooks: an account registers
https endpoints, each with the event types it wants and a secret of its own, and
the project POSTs each matching event to it -- signed, retried and recorded.

## Sending an event

Code with something to say queues it; nothing is sent inside the request:

```python
from apps.webhooks.services import emit

emit(order.customer, "shop.order.paid", {"order": str(order.id)})
```

`manage.py webhooks_deliver` sends whatever is due. Schedule it (every minute
from cron or a systemd timer is plenty). A delivery that fails is retried after
`DJANGO_WEBHOOKS_BACKOFF_SECONDS`, then twice that, four times that, and so on,
until `DJANGO_WEBHOOKS_MAX_ATTEMPTS` is reached and it is marked `failed`. Every
try is kept as a `DeliveryAttempt`, readable at
`GET /api/v1/webhooks/{id}/deliveries`.

`POST /api/v1/webhooks/{id}/ping` queues a `ping` event to try an endpoint, and
`POST /api/v1/webhooks/{id}/deliveries/{delivery_id}/redeliver` queues a finished
delivery again with the same `id` in its body. Neither sends anything itself.
A delivery that had used up its attempts gets one more.
Both count against one per-account hourly cap, `DJANGO_WEBHOOKS_MANUAL_SENDS_PER_HOUR`,
over every transport; past it the answer is `429`.

`GET /webhooks/{id}/deliveries` takes `status` (`pending`, `succeeded`, `failed`) and `event`.
`POST /webhooks/{id}/deliveries/redeliver-failed` queues the endpoint's failed deliveries again,
oldest first: at most 100 a call, each counted against the same hourly cap, and `remaining` says
how many are left.

A receiver that answers `429` or `503` with `Retry-After` is left alone for at least that long.
No wait, asked for or computed, is longer than a day.

## Subscribing

`events` holds exact types (`shop.order.paid`), whole branches (`shop.order.*`) or `*` for
everything. A star is only allowed as the last part.

`DJANGO_WEBHOOKS_APP_EVENTS=true` queues the installed apps' own events for the account they
belong to:

| Event | Payload |
| --- | --- |
| `shop.order.paid` | `id`, `number`, `total`, `currency`, `items` |
| `shop.review.published` | `id`, `product_id`, `rating` |
| `wallet.entry.settled`, `.failed`, `.cancelled`, `.expired`, `.reversed` | `id`, `kind`, `direction`, `method`, `amount`, `wallet_currency`, `status`, `reference`, `created_at`, `settled_at` |
| `club.level.changed` | `club`, `level`, `position` |

Amounts are strings, so no precision is lost.

## Verifying a delivery

Each request carries `X-Webhook-Event` and
`X-Webhook-Signature: t=<unix seconds>,v1=<hex>`, where `v1` is
HMAC-SHA256 with the endpoint's secret over `"<t>." + raw body`. Recompute it,
compare in constant time, and reject a `t` that is too old.

`POST /webhooks/{id}/rotate-secret?grace_minutes=60` (up to a week) signs with the new
and the old secret until the hour is over: the header then carries two `v1` values, and a receiver
accepts the delivery if either matches. Without it the old secret stops at once.

## SSRF

Only `https` URLs are accepted, and the host's every resolved address must be
public: private, loopback, link-local and reserved ranges are refused when the
endpoint is registered **and again before each send**. Redirects are not followed.

## Routes

<!-- generated:routes -->
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/webhooks` | Bearer | List this account's webhook endpoints |
| `POST` | `/api/v1/webhooks` | Bearer | Register a webhook endpoint |
| `DELETE` | `/api/v1/webhooks/{endpoint_id}` | Bearer | Delete a webhook endpoint |
| `PATCH` | `/api/v1/webhooks/{endpoint_id}` | Bearer | Change, pause or resume a webhook endpoint |
| `GET` | `/api/v1/webhooks/{endpoint_id}/deliveries` | Bearer | Recent deliveries to an endpoint, with every attempt |
| `POST` | `/api/v1/webhooks/{endpoint_id}/deliveries/redeliver-failed` | Bearer | Queue an endpoint's failed deliveries again |
| `POST` | `/api/v1/webhooks/{endpoint_id}/deliveries/{delivery_id}/redeliver` | Bearer | Queue a finished delivery again |
| `POST` | `/api/v1/webhooks/{endpoint_id}/ping` | Bearer | Queue a test event |
| `POST` | `/api/v1/webhooks/{endpoint_id}/rotate-secret` | Bearer | Replace the signing secret |
<!-- /generated:routes -->

## Settings

<!-- generated:settings -->
| Environment variable | Required | Purpose |
| --- | --- | --- |
| `DJANGO_WEBHOOKS_ENABLED` | **Yes** | whether this deployment carries outgoing webhooks at all. |
| `DJANGO_WEBHOOKS_MAX_ATTEMPTS` | Optional | how many times a delivery is tried before it is marked failed. 1 or more. |
| `DJANGO_WEBHOOKS_BACKOFF_SECONDS` | Optional | the wait after the first failure; it doubles after each one. 1 or more. |
| `DJANGO_WEBHOOKS_DISABLE_AFTER_FAILURES` | Optional | consecutive failed tries that switch an endpoint off; zero never does. 0 or more. |
| `DJANGO_WEBHOOKS_TIMEOUT_SECONDS` | Optional | how long one delivery waits for the receiver to answer. 1 or more. |
| `DJANGO_WEBHOOKS_MANUAL_SENDS_PER_HOUR` | Optional | pings and redeliveries one account may queue an hour; 0 is no cap. 0 or more. |
| `DJANGO_WEBHOOKS_APP_EVENTS` | Optional | whether paid orders, published reviews, wallet movements and club levels are sent as webhook events. |
<!-- /generated:settings -->

## Models

<!-- generated:models -->
#### `Delivery`

One event bound for one endpoint, retried until it lands or gives up.

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | primary key, not editable |
| `endpoint` | ForeignKey | → `webhooks.Endpoint` |
| `event` | Char |  |
| `payload` | JSON |  |
| `status` | Char |  |
| `attempts` | PositiveInteger |  |
| `next_attempt_at` | DateTime | nullable |
| `created_at` | DateTime | not editable |

#### `DeliveryAttempt`

What happened the one time a delivery was tried. A record, never edited.

| Field | Type | Notes |
| --- | --- | --- |
| `id` | BigAuto | primary key |
| `delivery` | ForeignKey | → `webhooks.Delivery` |
| `number` | PositiveInteger |  |
| `status_code` | PositiveInteger | nullable |
| `error` | Text |  |
| `duration_ms` | PositiveInteger |  |
| `created_at` | DateTime | not editable |

#### `Endpoint`

An https URL an account wants told about some of its events.

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | primary key, not editable |
| `owner` | ForeignKey | → `accounts.User` |
| `url` | Char |  |
| `events` | JSON |  |
| `secret` | Char |  |
| `previous_secret` | Char |  |
| `previous_secret_expires_at` | DateTime | nullable |
| `is_active` | Boolean |  |
| `consecutive_failures` | PositiveInteger |  |
| `created_at` | DateTime | not editable |
<!-- /generated:models -->

## Admin

<!-- generated:admin -->
| Model | Editable | Actions | Columns |
| --- | --- | --- | --- |
| `Delivery` | Yes | — | `event`, `endpoint`, `status`, `attempts`, `next_attempt_at`, `created_at` |
| `Endpoint` | Yes | — | `url`, `owner`, `is_active`, `created_at` |
<!-- /generated:admin -->

## Changing, pausing and switching off

`PATCH /webhooks/{id}` changes `url`, `events` or `is_active` (GraphQL `updateWebhookEndpoint`,
gRPC `Update`). A paused endpoint keeps its queued deliveries until it is resumed.
`DJANGO_WEBHOOKS_DISABLE_AFTER_FAILURES` (0 = never) pauses an endpoint after that many failed
tries in a row; resuming it resets the count.

Deliveries connect to the address that passed the private-address check, and ignore
`HTTP(S)_PROXY`.
