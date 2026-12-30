# Feature flags

A flag has a key, a global on/off switch, optional per-account overrides and an
optional percentage rollout. Optional like every feature app: naming it in
`DJANGO_FLAGS_ENABLED` installs its two tables, its routes and its admin, and a
project that does not name it never imports the package.

## Asking whether a flag is on

    from apps.flags import is_enabled

    if is_enabled("new-checkout", request.user):
        ...

For an experiment, give the flag `variants` (`{"control": 50, "blue": 50}`) and ask which group
the account is in:

    from apps.flags import variant

    if variant("new-checkout", request.user) == "blue":
        ...

The answer is stable per account and `""` when the flag is off, has no variants or the caller is
anonymous. Changing the weights moves some accounts to another group.

`apps.flags.is_enabled` answers `False` when the app is not installed, so any
app may call it unconditionally. An unknown key is off.

## How a flag is evaluated

1. An override for the account wins, whether it says on or off.
2. Otherwise, with `staff_preview`, it is on for staff.
3. Otherwise a flag whose switch is off, or that is outside `starts_at` and `ends_at`, is off.
4. Otherwise, with no rollout (or 100), it is on for everybody.
5. Otherwise the account is admitted when a stable hash of its id and the
   key, reduced to 0-99, is below the rollout percentage. Hashing with the key
   gives each flag a different slice of accounts, and raising the percentage
   only ever adds accounts to the ones already in. Anonymous callers have no
   id to hash, so a partial rollout leaves them out.

Each flag's definition is cached for five minutes in the default cache and
dropped whenever the flag or one of its overrides is saved or deleted (bulk
`.update()` sends no signal; call `apps.flags.services.forget(key)` after one).

## Who may do what

Any signed-in account reads `GET /flags/me` (GraphQL `myFlags`, gRPC
`MyFlags`): every flag, evaluated for itself. Everything else -- listing,
saving, deleting, pinning an override -- is staff only, over all three
transports and the admin. Over gRPC, protobuf has no null scalar, so a
`rollout_percentage` of `-1` means none and an override is cleared with
`clear: true`.

Saving, deleting and pinning are written to the audit log with the old and new values.

From a shell, `manage.py flags` lists every flag and
`manage.py flags new-checkout --on --rollout 25` changes one (`--off`, `--everybody` to drop the
rollout, `--create` for a new key).

## Routes

<!-- generated:routes -->
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/flags/` | Bearer | Every flag (staff) |
| `GET` | `/api/v1/flags/me` | Bearer | Every flag, evaluated for you |
| `DELETE` | `/api/v1/flags/{key}` | Bearer | Delete a flag (staff) |
| `GET` | `/api/v1/flags/{key}` | Bearer | One flag (staff) |
| `PUT` | `/api/v1/flags/{key}` | Bearer | Create or replace a flag (staff) |
| `PUT` | `/api/v1/flags/{key}/overrides/{user_id}` | Bearer | Pin a flag for one account (staff) |
<!-- /generated:routes -->

## Models

<!-- generated:models -->
#### `Flag`

One feature switch.

| Field | Type | Notes |
| --- | --- | --- |
| `id` | BigAuto | primary key |
| `key` | Slug | unique |
| `description` | Text |  |
| `is_enabled` | Boolean |  |
| `rollout_percentage` | PositiveSmallInteger | nullable |
| `starts_at` | DateTime | nullable |
| `ends_at` | DateTime | nullable |
| `staff_preview` | Boolean |  |
| `variants` | JSON |  |
| `created_at` | DateTime | not editable |
| `updated_at` | DateTime | not editable |

#### `FlagOverride`

One account's answer for one flag, whatever the switch and the rollout say.

| Field | Type | Notes |
| --- | --- | --- |
| `id` | BigAuto | primary key |
| `flag` | ForeignKey | → `flags.Flag` |
| `user` | ForeignKey | → `accounts.User` |
| `is_enabled` | Boolean |  |
<!-- /generated:models -->

## Admin

<!-- generated:admin -->
| Model | Editable | Actions | Columns |
| --- | --- | --- | --- |
| `Flag` | Yes | — | `key`, `is_enabled`, `rollout_percentage`, `starts_at`, `ends_at`, `updated_at` |
<!-- /generated:admin -->

## Setup

<!-- generated:settings -->
_This app requires no settings of its own._
<!-- /generated:settings -->

## Usage
