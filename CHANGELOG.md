# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.5.1] - 2026-12-30

### Fixed

- gRPC `SetPreferences` with `email_digest` and no `muted_levels` no longer unmutes every level.
  To unmute everything, send the request without either.
- `manage.py flags <key> --create` with no other option writes its audit entry.
- The expiry mail for an API key whose name holds a newline is sent instead of failing on every run.

## [2.5.0] - 2026-12-30

**Upgrading.** Run `manage.py migrate`: apikeys, files, flags, notifications, shop and webhooks each add a migration.

### Security

- `DJANGO_TRUSTED_PROXY_COUNT`: the client address is read from the entry your own proxies vouch
  for. Set it in production (0 for no proxy); unset, a caller can still choose the address that is
  throttled and recorded, as before.

### Added

- Webhooks: wildcard subscriptions (`shop.order.*`, `*`), `status` and `event` filters on
  deliveries, requeueing all failed deliveries of an endpoint, and secret rotation with a grace
  period in which deliveries carry both signatures.
- Webhooks: `Retry-After` on a 429 or 503 is honoured, up to a day.
- `DJANGO_WEBHOOKS_APP_EVENTS` (off by default) sends paid orders, published reviews, wallet
  movements and club levels as webhook events.
- API keys: address allowlist, hourly limit, editing a live key, and `manage.py apikeys_expiring`,
  which mails owners before a key expires.
- Feature flags: start and end dates, staff preview, weighted variants for experiments
  (`apps.flags.variant`), `manage.py flags`, and an audit entry for every change.
- Files: rename, search and type filter, usage against the quota, a `sha256` checksum,
  download-limited share links, and listing or revoking links one by one.
- Notifications: mark a chosen set read, `expires_at`, and an opt-in email digest sent by
  `manage.py notifications_digest`.
- Shop: coupon limit per customer, reordering, orders by status, review breakdown and rating
  filter, a low-stock list for staff, `manage.py shop_cancel_unpaid` and `manage.py
  shop_sales_report`.

### Performance

- The test suite is faster: gRPC tests run inside the test's own transaction, the generator's
  tests run each project's suite once, and a generated project's `make test` runs in parallel
  (`pytest-xdist`).
- `manage.py authdocs` builds the API schema once, not once per page.
- Listing feature flags takes two queries however many there are; it took two more per flag.
- The on-sale list loads the page it shows instead of the whole catalogue with its images, tags
  and offers.

### Fixed

- A rate-limit window ending between two cache calls no longer answers 500.
- Webhooks: a `DJANGO_WEBHOOKS_MAX_ATTEMPTS` above about 33 no longer crashes the delivery run on
  a date out of range. No wait is longer than a day.
- A forwarded address with a port, or that is no address at all, no longer fails a sign-in on
  PostgreSQL.
- Feature flags: a read during a save no longer keeps the old answer cached for five minutes, and
  a key ending in a newline is refused.
- Files: a row whose bytes are gone from storage answers 404 rather than 500, and control
  characters are dropped from a file name.
- Shop: cancelling, settling or refunding an order could deadlock with a checkout for the same
  products; stock is now always locked in one order.
- Shop: collections and related products showed the shop's own price where the product page and
  the basket charged a cheaper seller's.
- Shop: one address the mail server refuses no longer stops every later stock alert, and a mail
  failure no longer undoes a return decision.

## [2.4.2] - 2026-12-29

- Type fix: `api_tags` accepts typed route tables, so `make check` passes with mypy 2.5, here and in the generated project.
- Type fix: `make check` passes with django-unfold 0.113, which now ships types, here and in the generated project.

## [2.4.1] - 2026-12-27

- Search engines: canonical URL on the published web page.
- Landing page: clearer layout on phones and desktop, with no sideways scrolling.
- gRPC stubs regenerated with grpcio-tools 1.86.1, here and in the generated project.

## [2.4.0] - 2026-12-22

Run `manage.py migrate`: accounts, files, notifications, shop and webhooks each add one migration.

### Security

- Webhook sends connect to the address that passed the private-address check, closing a DNS
  rebinding SSRF. IPv6 addresses that embed a private IPv4 one (NAT64, 6to4) are refused.
- `token=` is blanked in uvicorn's log lines, so share links do not leave their token there.
- Every cell of the wallet CSV is quoted, against formula injection in semicolon-locale spreadsheets.
- A password-reset code stops working once the account's email address changes.

### Added

- Change, pause and resume webhook endpoints; `DJANGO_WEBHOOKS_DISABLE_AFTER_FAILURES` (off by
  default). Endpoints now report `consecutive_failures`.
- API key rotation with a grace period.
- `DJANGO_FILES_QUOTA_MB` (off by default) and expiring, revocable file share links.
- Back-in-stock alerts (`manage.py shop_stock_alerts`) and order return requests with staff approval.
- Muted notification levels.
- Wallet CSV statement for a date range.
- Verified email address change (REST only).

### Changed

- Webhook deliveries ignore `HTTP_PROXY`/`HTTPS_PROXY`.
- A deactivated endpoint's queued deliveries now wait until it is reactivated; before, they were
  still sent.
- Webhook URLs with credentials, spaces or more than 2000 characters are refused.

### Performance

- Webhook requests go out with no transaction or row lock held. A worker that dies mid-send leaves
  the delivery to be retried after at least five minutes.
- Fewer queries for evaluating all flags, the unread support badge and desk statistics.

### Fixed

- On PostgreSQL, checkout and releasing an order's stock no longer fail with "FOR UPDATE cannot
  be applied to the nullable side of an outer join".
- A provider name longer than the profile column no longer fails a social sign-in on PostgreSQL.
- A receiver answering with something other than HTTP no longer crashes the delivery run.
- A malformed webhook URL port or bracket, or audit `actor_id`, answers 400 instead of 500.

## [2.3.0] - 2026-12-15

### Security

- `/users/me/delete` and `/users/me/delete/code` are now throttled per account at the login rate
  (they were not throttled at all for signed-in callers), and password and code guesses are capped
  even where no login method is installed.
- A passwordless social account can now be deleted in a social-login-only project, confirming with
  an emailed code.
- Account deletion now removes the upload records (file name and URL) of the support tickets it
  deletes.
- Stored files lose their bytes only after the delete commits, so a rollback (of an account
  erasure, for one) no longer leaves rows pointing at nothing.
- `DJANGO_LOG_FORMAT=text` escapes control characters and indents tracebacks, so a request path or
  any other client value cannot forge a log line.
- Webhook pings and redeliveries are capped per account across REST, GraphQL and gRPC
  (`DJANGO_WEBHOOKS_MANUAL_SENDS_PER_HOUR`, 60; 0 removes the cap).
- **API change:** the account export is `POST /users/me/export`, not `GET`, and asks for the same
  proof as deletion (password or emailed code, plus any second factor).

### Added

- **CORS allowlist and Content Security Policy**, both off by default:
  `DJANGO_CORS_ALLOWED_ORIGINS` (exact origins, `*` refused), `DJANGO_CSP_POLICY` and
  `DJANGO_CSP_REPORT_ONLY` through Django's own CSP middleware.
- **Scoped API keys** (`DJANGO_APIKEYS_ENABLED`; managed over REST, GraphQL and gRPC). Only hashes are stored, the key is shown
  once, keys expire (90 days by default, 365 at most) and can be revoked. No endpoint accepts one
  unless it declares `ApiKeyAuth("<scope>")`, and scopes must be listed in `DJANGO_API_KEY_SCOPES`.
  Ships with a migration.
- **Webhook test pings and redelivery** over REST, GraphQL and gRPC. Both only queue; sending stays
  with `webhooks_deliver`, with the same signing and private-address checks.
- **Docker and Compose** in generated projects (API, PostgreSQL, Redis), with a `postgres` extra
  for the driver. No secret is built into the image; the generator puts a random
  `POSTGRES_PASSWORD` in `.env`.
- **`manage.py prune`** deletes expired tokens, old sign-in events and finished webhook deliveries.
  Each `DJANGO_RETENTION_*_DAYS` window is 0 (keep everything) by default; `--dry-run` only counts.
- **Request IDs and structured logging.** Every response carries `X-Request-ID` (a well-formed
  incoming one is kept). `DJANGO_LOG_FORMAT=json` or `text` logs each request and every record with
  that ID; unset leaves Django's logging alone.
- **Account data export and deletion.** `POST /users/me/export` and `POST /users/me/delete`. Deletion
  asks again for the password (or an emailed or texted code, plus the second factor if enrolled),
  anonymises the account rather than removing its row, keeps wallet, order and audit records, and is
  refused while the wallet holds money or an order is in progress. REST only.
- **The generator writes `.env`** with a random `DJANGO_SECRET_KEY` and
  wallet webhook secrets (the sample's are public), and takes `--with` and `--auth`
  to turn feature apps and login methods on. An existing `.env` is never overwritten.
- **Shared Redis cache.** `DJANGO_CACHE_URL` makes Redis the Django cache (off by default, needs the
  `redis` extra). `/health/ready` then reports a `cache` check, and the health probes are no longer
  rate-limited, so they answer while the cache is down.

### Changed

- Dependencies upgraded to their latest releases; Django 6.1 or newer is now required.
- Python 3.12 or newer is supported again (2.2.2 required 3.15); development and CI use 3.15.3.

## [2.2.2] - 2026-12-08

- Licensed under MIT. Requires Python 3.15; dependencies upgraded. No change to the public API.

## [2.2.1] - 2026-11-30

### Added

- **A landing page.** In this repository, `/` now serves a page with a Three.js network globe, the opt-in
  apps, the login methods, the four transports, a quick start and an FAQ. Three.js
  0.170.0 is vendored under `src/static/vendor/three` rather than loaded from a CDN,
  and `STATICFILES_DIRS` now includes `src/static`.
- **The landing page on GitHub Pages.** `scripts/build_landing_site.py` renders the
  same template without Django, and `.github/workflows/pages.yml` deploys it from
  `main` to <https://ctrlaltdevelop.github.io/django-ninja-starter/>.

## [2.2.0] - 2026-11-26

### Added

- **`apps.audit`: an append-only audit log.** Who changed what and when (actor,
  action, target, JSON diff, request IP), readable by staff over REST, GraphQL and
  gRPC and never editable on any transport. Shop orders and wallet back-office
  changes write entries. Always installed.
- **`apps.files`: owned file uploads** (`DJANGO_FILES_ENABLED`). Django's storage
  API, local or S3; sniffed content types, random storage names, owner-or-staff
  access. Shares its validation with support attachments.
- **`apps.webhooks`: signed outgoing webhooks** (`DJANGO_WEBHOOKS_ENABLED`).
  Per-endpoint secrets, HMAC-SHA256 signatures, retries with exponential backoff
  through `manage.py webhooks_deliver`, every attempt recorded, and private,
  loopback and link-local targets refused at send time.
- **`apps.flags`: feature flags** (`DJANGO_FLAGS_ENABLED`). A global switch,
  per-account overrides and a stable percentage rollout; `is_enabled(key, user)`
  is cached and invalidated on save.

### Changed

- **Relicensed from MIT to AGPL-3.0-only.** Releases from 2.2.0 on are under the
  GNU Affero General Public License v3; earlier releases keep their MIT license.
- **Releases publish from this repository's own workflow.** PyPI's
  trusted publishing rejects the shared reusable publish workflow with
  `invalid-publisher`, so the build and publish jobs live in `release.yml`, still run by
  publishing a GitHub Release.

## [2.1.1] - 2026-10-15

### Changed

- **`cryptography` and `redis` accept their current major versions**, here and
  in the generated project: `cryptography<51` and `redis<9`. The challenge store
  dropped two casts and widened one that redis 8's own type hints now contradict,
  which is all the newer driver asked for.

### Fixed

- **The in-process challenge store no longer grows for the life of the process.**
  Nothing expires a key in a dict, and `LocMemChallengeStore` dropped a lapsed
  record only when something looked that same key up again -- which a code that
  is requested and never used, and every rate-limit counter, never are. One per
  address, per destination and per account tried were held until a restart, so an
  anonymous caller could grow a worker's memory by asking. The two write paths
  sweep what has expired first.

## [2.1.0] - 2026-09-30

### Added

- **The shop announces what happened: `apps.shop.signals`.** `order_paid` when a
  payment settles and `review_published` when a review goes public, both after
  commit and both once. Approval is a queryset `update`, which sends no
  `post_save`, so until now nothing outside the shop could hear a moderated review
  at all.
- **The club hears the shop, the wallet and the sign-in trail by itself.** Each
  bridge connects to signals its app already sends and none of those apps calls
  the club, so missions on `shop.order.paid`, `shop.review.published`,
  `accounts.user.signed_in` and `club.member.joined` now pay. Until now only the
  wallet's events were delivered: the rest were registered and offered in the
  admin's dropdown, and nothing ever sent them.
- **Club XP can no longer be carried, replayed or used to dodge a suspension.** An
  award records the club that paid it and a member's XP is their current club's,
  so moving clubs no longer lands somebody high on a new ladder. A mission needing
  several events counts each `reference` once, so one redelivered event cannot
  finish it. A suspended member can no longer lift the suspension by leaving and
  joining again. `apps.club.track` returns nothing in a project without the club
  installed, as its docstring always said, instead of failing on an import.
- **A club new accounts join by themselves: `DJANGO_CLUB_JOIN_ON_SIGNUP`.** The
  slug of a club every account is put in as it is created -- by any route, social
  callbacks and the admin included -- which is what lets a mission on
  `accounts.user.registered` pay anybody. A slug naming no club is logged and
  never fails a sign-up.
- **Granting XP by hand has a screen.** A member's admin page links to it; it
  writes through the service with a reason and the operator's name, and a form
  submitted twice grants once. The form existed before, and nothing rendered it.
- **The generated project's `.env` ships the wallet off**, like every other
  feature app. It shipped on, and the test guarding that promise did not list the
  wallet or the club.
- **The example project turns the club on and tours it**, as section 12: a welcome
  paid on joining, then a sign-in, an order and a deposit each paying XP without
  the client reporting any of them, checked against the award ledger and against
  the club's router.
- **A new feature app: `apps.wallet`.** A wallet per account, every way money
  gets in and out, and a balance that is **derived from the movements rather than
  stored beside them** -- because a balance column is a second copy of a fact the
  entries already hold, and the two disagree the first time a process dies
  between writing an entry and updating the column. Reading is the last
  checkpoint plus the entries written since it, and `manage.py wallet_archive`
  folds settled entries into checkpoints -- daily, or once twenty have piled up
  -- so that second number stays small. A pending entry is never folded, however
  old: a checkpoint is a number written down, and folding in something still free
  to change would make it wrong later.
- **A wallet answers with several numbers, never one.** `settled` is what is
  there, `available` is `settled` less what pending payouts have already claimed,
  and `projected` is where it lands if everything outstanding succeeds. A client
  shown a single figure has to guess whether it may be spent, and it guesses
  kindly -- so `available` is named, documented, and the one to authorise against.
- **Ways to pay are configured by an administrator, not compiled in.** What a
  card *is* -- clears in seconds, chargeable back for months -- is a fact about
  cards, declared in `methods.py` and reviewed in code. Which processor this
  deployment runs, what it charges, which currencies it takes: rows in
  `catalog.py` that change on a Tuesday without a release. `GET /wallet/methods`
  is the only place a client can learn them, and `manage.py wallet_methods` seeds
  one per rail, switched off and charging nothing -- it will not guess at a
  commission, because a fee invented by a command is a fee somebody eventually
  charges a customer without having decided to.
- **Fees are priced by the same function that quotes them.** Commission, tax,
  processing cost and the chain's own fee, each recorded against the entry as its
  own line, so a customer sees "commission 2.90, tax 0.58" rather than an
  unexplained 3.48. A tax can be charged on the fees rather than the amount --
  which is how VAT on a payment commission actually works -- and `POST
  /wallet/quotes` calls the identical code path the deposit will, so the figure
  quoted is the figure charged. Charges are copied onto the entry when applied:
  renegotiating a commission must not rewrite last month's receipts.
- **Crypto knows about chains, and never guesses one.** The same asset on two
  chains is one balance to a customer and two incompatible destinations to the
  network -- paying the wrong one does not fail, it confirms and the money is
  gone. So each chain is its own row with its own fee, confirmations and address
  pattern; a payout must name the chain; and an address that does not match it is
  refused before it is sent.
- **Movements can be requests.** `approval` is a second axis, independent of
  `status`: one is what the money is doing, the other what a person decided, and a
  deposit can be waiting on the bank *and* on the back office at once. A method
  that requires approval -- the default for a new one -- produces a movement that
  cannot settle until an operator applies it in the admin. Refusing it stays
  possible without permission, because refusing money is never the dangerous
  direction.
- **A reversal is two facts, and both of them count.** Undoing a settled
  movement writes an opposing entry rather than editing the original -- the
  original really did happen, and a ledger that rewrites what happened cannot be
  reconciled against the rail that still remembers it. Which is why a `reversed`
  entry goes on counting towards the balance: if marking it also removed it, the
  opposing entry would take the same money away a second time and the wallet
  would be short by the amount of the original, permanently, with nothing
  afterwards to say why. Read `reversed` as "this happened, and its counterpart
  happened too".
- **Transfers between two wallets here are free, and cannot be made otherwise.**
  The money never leaves, so nothing was spent moving it; a fee saved against the
  internal rail is refused at the point somebody tries to store it, so this is a
  property of the app rather than a default an afternoon in the admin could
  quietly change.
- **Currency conversion at a published rate.** A movement can be named in a
  currency the wallet is not held in: it is charged in that currency, then
  converted. The spread is always taken against the customer and published beside
  the rate rather than folded into it, a pair quoted one way converts both ways
  off its reciprocal, and a pair with no rate is refused rather than converted at
  one. Rate rows are superseded, never edited, so "what did we convert at?" stays
  answerable.
- **An entry says whether it is part of the balance, not just whether it
  settled.** The two differ for exactly one status and that status is the one
  that matters: a reversed entry is no longer `settled` and still counts, because
  the entry written to undo it is what takes the money back. Adding the
  `signed_amount` of every movement with `counts_towards_balance` set reproduces
  the balance exactly, which is the contract a ledger owes anybody reconciling
  against it. A reversal also keeps the moment it originally settled -- "when did
  this clear?" starts being asked the day a chargeback lands.
- **A movement that is already over cannot be applied or refused.** Approval and
  status are independent axes, so an account cancelling its own request leaves a
  row that is `cancelled` and still `requested` -- and nothing stopped an operator
  approving it. No money moved, because the state machine will not settle a
  cancelled entry, but the trail ended up saying somebody approved a payment that
  had been withdrawn. Those rows also leave the back office queue, which now holds
  only what a person can still act on rather than rows nobody can clear.
- **The wallet's page-size settings are read rather than merely declared.**
  `DJANGO_WALLET_PAGE_SIZE` and `DJANGO_WALLET_MAX_PAGE_SIZE` were documented,
  validated against each other by a settings rule, and ignored by a hard-coded
  constant. A listing now serves the size the deployment chose and every
  transport echoes back the page it actually served, not the one that was asked
  for -- a client paging on its own number would have stepped over the rows the
  ceiling clamped away.
- **The wallet is proved to work alone, not merely to install alone.** Enabling
  only `DJANGO_WALLET_ENABLED` leaves a project of exactly three of its own apps
  -- accounts, common and the wallet -- with no login app installed at all, which
  means the router's bearer auth is genuinely absent and its `ImportError` guard
  genuinely fires. `tests/test_app_isolation.py` now drives the whole round trip
  in that configuration over Django's own session: configure a method, quote a
  deposit, make it, settle it, and check the balance matches the quote to the
  last place. Booting is not the claim; with a wallet the gap between "it
  installed" and "it works" is somebody's money.
- **Every write that depends on a balance takes the wallet's row lock first.**
  Two withdrawals of eight against a balance of ten would otherwise both pass a
  check made on an unlocked read. Pricing happens outside the lock, since it
  touches no wallet; a transfer locks both wallets in primary-key order so two
  crossing transfers cannot deadlock; and every write takes a `reference` unique
  per wallet, so a client retrying on a timeout gets the first entry back rather
  than moving the money twice.
- **The walkthrough tours every wallet route, not a selection.** Section 11 now
  shows a deposit a signed webhook fails as well as settles, a request refused
  as well as applied, a payout cancelled, a free transfer read back from the
  recipient's side, and a chargeback written beside the deposit it reverses. It
  runs both management commands, `wallet_methods` and `wallet_archive`. At the
  end it asks the app's routers what exists and fails if it skipped a route, as
  the support section does. The admin section refuses a waiting request from the
  changelist's own action.
- **`make serve` serves the static files too.** `runserver` quietly installs a
  handler that serves `STATIC_URL` from the finders; an ASGI server does not, so
  a project served the way its own WebSockets require loaded its admin with no
  stylesheet -- the pages answered 200 and the CSS answered 404, with nothing to
  say why. `config/asgi.py` now installs the same handler while `DEBUG` is on,
  and leaves it out otherwise, exactly as `config/urls.py` does for media.
- **`make serve --reload` notices a changed template.** uvicorn's reloader
  watches Python files only, so an edited template went on serving its old self
  until somebody restarted by hand; the target now passes `--reload-include` for
  HTML, CSS and JavaScript, and the `asgi` extra carries `watchfiles`, without
  which uvicorn ignores those flags with a warning.
- **A misconfigured deployment no longer boots.** `config/wsgi.py` and
  `config/asgi.py` run the system checks before serving anything, so an app you
  turned on and left half-configured stops the process with the report
  `manage.py check` would have printed. Only errors stop it -- a warning is an
  opinion, and refusing to start over one would make the warning level useless
  -- and `SILENCED_SYSTEM_CHECKS` means the same thing here as everywhere else.
  `DJANGO_SKIP_PREFLIGHT=true` serves anyway. Previously only `manage.py` ran
  the checks, which left them unenforced in the one environment where a wrong
  setting matters most: under Gunicorn or Uvicorn the process started cleanly
  and failed later, one request at a time.
- **`apps.cms` and `apps.shop` declare settings contracts.** Both carried
  `settings_docs` -- rows that documented their settings and validated none of
  them -- while `notifications` and `support` were checked. All four now declare
  an `AppSettings`, so every feature app is held to the same standard and
  `DJANGO_SHOP_CURRENCY=dollars` is refused at boot rather than quoted on a
  product page.
- **Every feature app declares its own `*_ENABLED` flag as a requirement.** That
  flag is what installs the app, so an app installed with it off means somebody
  edited `INSTALLED_APPS` by hand -- a deployment that migrates the tables and
  publishes none of the routes. It now says so instead of being discovered.
- **Requirements can describe a value's shape, a condition, and a
  relationship.** `pattern` matches where enumerating `choices` is hopeless (a
  currency is any three capitals, a socket mount is anything starting with a
  slash); `applies_when` gates a requirement on the rest of the configuration,
  so a Redis URL is only demanded once the broker is the Redis one; and
  `AppSettings.rules` reports what no single requirement can see -- a default
  page size above the ceiling meant to clamp it is two reasonable numbers in the
  wrong order.

- **A live chat desk in the admin**, at `Support -> Live chat`
  (`/admin/support/ticket/chat/`): the queue on the left, one conversation on
  the right, and a single WebSocket under both, so a client's message appears
  while an agent is reading the thread rather than on the next page load. It
  posts no form -- the queue and its filters, the thread, sending, internal
  notes, the typing indicator, claiming, status and priority are all commands on
  the support socket, so the desk screen and a customer's chat widget exercise
  one protocol and cannot drift apart. It authenticates with the admin's own
  session cookie, and says which of the two reasons it is not live -- no `ws`
  transport, or a WSGI server -- rather than hanging on an empty queue.
- **A live bell in the admin header**, on every page, beside the environment
  badge: a count of what is unanswered and a toast when something arrives, fed
  by the notification socket and the support one. Served as `/admin/live.js`
  with this deployment's socket paths rendered into it, injected through
  `UNFOLD["SCRIPTS"]`, and absent entirely when no app publishes a socket for it
  to open. It mounts into the theme's header, the plain admin's user tools, or
  the corner of the window, in that order. The count is the server's own rather
  than a tally the page keeps, so it survives a reconnect and a second tab; the
  backlog a socket replays on connect is counted and not announced; and a
  message the desk screen has already shown is not repeated up here.
- **A `Support` group in the admin sidebar**, led by the live screen, with the
  ticket records, categories, tags, canned replies and attachments beneath it.
- **`apps.support`: live chat and support tickets, as one app.** Enabled by
  `DJANGO_SUPPORT_ENABLED=true` alone, and like the other feature apps it lives
  entirely in its own directory and can be copied out or deleted without leaving
  a hole. The design is one sentence: **a ticket is a conversation.** A `Ticket`
  is a thread, a `Message` is something somebody said in it, and `kind` says
  whether it is being used as a live chat or as a filed problem with a subject,
  a category and a deadline. Nothing about the storage differs between them, so
  a chat that turns out to be a real problem is promoted by giving it a subject
  rather than by copying rows into a second table.
- **The whole surface over four transports**: HTTP, a WebSocket, GraphQL and
  gRPC, under the same names with the same arguments, the same replies and the
  same refusal titles. Every rule about who may do what is decided once in
  `services.py`, so the four cannot disagree about who may close a ticket or
  read a note -- which is the failure mode a four-transport app otherwise has
  four chances to hit.
- **Staff-only notes live in the thread they belong to**, in the order they were
  written, and are dropped from every list a client can reach and again on the
  way out of the socket. A thread whose notes are somewhere else is a thread
  nobody reads in order.
- **An SLA stored as two deadlines, never as a breach flag.** The windows are
  promised by the category and copied onto the ticket when it is opened, so
  editing the category later does not rewrite the promise made to tickets
  already open under it, and a breach is true the instant it is true rather than
  whenever a job last ran.
- **Read state per participant**, one row carrying `last_read_at` rather than a
  receipt per message. Marking read never moves the watermark backwards and does
  not move it at all when there was nothing unread, so a scroll handler can fire
  it as often as it likes and "you have caught up" stays a different answer from
  "there was nothing to catch up on".
- **Attachments in two steps.** A file is uploaded over HTTP -- the one half of
  the app that has to be, because a WebSocket frame is JSON and cannot carry a
  multipart body -- and the message claiming it goes over whichever transport
  the client is already using. An upload is claimable exactly once, by its
  owner, which is what makes naming somebody else's id a refusal rather than a
  way to read their file.
- **A queue the desk actually works**: assignment and claiming, priorities, tags,
  canned replies, participants invited into a thread, filters for what is
  unassigned, what is late and what is live, search across subject, body and
  reference, and a stats endpoint. The admin adds an SLA column, a waiting
  column, and three bulk actions -- the only three that are safe to do to a
  hundred rows at once.
- **`manage.py support_prune`**, and nothing that deletes anything without it.
  With no retention window set it refuses rather than treating zero as "delete
  everything", and only closed tickets are ever pruned: an open one is somebody's
  unanswered question however old it is, and `resolved` is the desk's opinion
  rather than the client's agreement.
- **A tour of all of it** in `examples/walkthrough.py`, from both sides of the
  desk, ending with two sockets open at once -- and `docs/support.md` beside it.
  "All of it" is checked rather than claimed: the section asks the router and
  the socket's command tuple what exists and fails the tour if it left anything
  out, so a route added without being shown here stops the suite.
- **Channels, private groups and direct messages**, on the same thread,
  participant and read-state machinery, because a ticket was already a
  conversation. `Kind` now has two families: the **desk** kinds -- `chat` and
  `ticket` -- which staff see every one of, because working the queue is the
  job, and the **room** kinds -- `channel`, `group` and `direct` -- which staff
  have no standing in at all. A channel is discoverable and anybody signed in
  may join it; its address is refused when taken rather than suffixed, since
  `general-2` is a different room from the one somebody asked for. A group is
  created with its members and is invisible to everyone else. A private chat is
  exactly two accounts, deduped by a sorted key, so both people opening it at
  once land in one conversation rather than in two halves of one. All of it on
  all four transports under the same names, and `slug` is on the shared payload
  so a client can link to `#general` rather than to a uuid.
- **`is_staff` buys nothing in a room.** `TicketQuerySet.visible_to` is the one
  place the line is drawn, and it grants staff the desk and only the desk. An
  agent cannot read a group they were not added to or a private chat between two
  customers, and `test_rooms.py` spends most of its length on an agent being
  told no -- because a support desk that could read its customers' private
  conversations would be a surveillance tool with a help widget attached.

- **Money can be put back, given up on, and corrected by hand.** Three things the
  service could already do and nothing could reach. A chargeback now arrives the
  way a settlement does -- a `reversed` event on the signed rail webhook -- and an
  operator has the same verb as an admin action. A pending movement nothing ever
  confirmed now expires: `DJANGO_WALLET_EXPIRE_AFTER_HOURS` says after how long,
  `manage.py wallet_expire` is the job that does it, and until one of them ran, a
  rail that simply never answered held an account's money out of `available`
  forever. And the four kinds a back office writes -- a bonus, a fee, a credit or
  debit adjustment -- have a service method and the app's only add form, which
  writes through `WalletService.adjust` so a correction typed by hand still takes
  the wallet's lock and is still refused when the funds are not there.
- **A wallet can be frozen and closed, with the checks a status change needs.**
  `WalletService.set_wallet_status`, published as admin actions rather than an
  editable status field. Frozen refuses payouts and still takes money in, which
  is what a compliance hold means; closed is refused while a settled balance or a
  pending movement would be stranded by it, and a closed wallet stays closed.
- **The wallet announces what it did.** `apps.wallet.signals` carries
  `entry_recorded`, `entry_settled`, `entry_failed`, `entry_reversed`,
  `payout_ready` and `wallet_status_changed`, sent after commit, so notifications
  or a payout integration can listen without the wallet importing either.
- **GraphQL and gRPC take `metadata` on a movement, as REST always did.** The
  same call through a different transport wrote a different row; it no longer
  does.

### Security

- **View-only staff could move money and publish content.** No admin action
  declared a permission, and Django then offers an action to anybody who can
  open the list -- so an account with only `view_walletentry` could approve and
  settle a deposit nobody made, and a content editor with only `view_page` could
  put an unreviewed draft live. Every wallet, cms and site-event action now needs
  `change`.
- **GraphQL and REST disagreed about CSRF, and both were wrong.** GraphQL was
  not CSRF-exempt, so every bearer client -- a mobile app, a SPA, `curl` -- got a
  `403`; REST was exempt, so in the `none` token mode a write carried only by the
  session cookie needed no CSRF token at all. One helper now decides for both: a
  bearer request passes, a session-authenticated write must carry a CSRF token.
- **A review showed its author's phone number.** The author was
  `get_username()`, which for a phone sign-up is built from the number, and the
  review list is public. The club leaderboard showed every member the same login
  identifier. Both now publish a display name -- first word and last initial --
  or a neutral fallback.
- **A signed-out socket handed one account's feed to the next.** A connection
  cannot leave a channel it has joined, so signing a second account in on it
  delivered the first account's notifications. It now refuses any other account,
  and re-checks its credential about once a minute so a revoked token or a
  deactivated account stops receiving.
- **Private rooms leaked to the desk and to people who had left them.** New
  groups and direct chats were announced on the staff channel; a group's creator
  could read it after leaving; posting, typing and presence silently rejoined a
  room; and the admin listed every group and DM. Rooms are now their members'
  alone, and the admin shows desk threads and public channels only.
- **Upload filters checked the name the file was not stored under.** `x.svg.`
  or `x.ſvg` passed the check and were saved as `.svg`. Both the cms and support
  now check the cleaned name, and neither accepts anything a browser would run
  (`.svg`, `.html`, `.xml`, `.js`).
- **A customer could forge who settled their money.** `metadata` accepted
  `settled_by_operator` and its siblings, so a deposit could name a staff member
  as the person who made it real. Those keys are refused from clients, and are
  left out of what a customer reads while signals still carry them.

- **Settling a movement from the admin recorded nobody.** `approve` and `reject`
  filled in `reviewed_by` and a reversal recorded `reversed_by_operator`, but
  `settle` and `fail` -- the action that turns a row into real money -- took no
  operator and wrote no `LogEntry`, so a staff member who settled a deposit
  nobody ever made left no trace of having done it. `settle`, `fail` and
  `expire_entry` now take `by`, and the admin actions pass the operator, who is
  recorded on the entry as `settled_by_operator`, `failed_by_operator` or
  `expired_by_operator`. A transition with no operator on it came from a rail's
  signed confirmation, the account itself, or the expiry job -- the absence is
  the answer, not a gap.
- **`metadata` had no size limit.** The one field on a movement a client fills in
  freely, unbounded, stored on every deposit, withdrawal and transfer and
  returned on every read of that entry -- so any authenticated account could put
  megabytes into the ledger a movement at a time and make everybody's history
  expensive to read. Capped at `DJANGO_WALLET_MAX_METADATA_BYTES`, 4096 by
  default, `0` for a deployment that limits request size at its edge.
- **The row locks are now actually tested.** The wallet's whole safety argument
  rests on `select_for_update`, which SQLite compiles away -- so on the default
  backend `test_concurrency.py` skipped itself and nothing, ever, had
  demonstrated that two withdrawals cannot both take the last of the money. CI
  gained a `locks` job: a real PostgreSQL service, the wallet suite run against
  it, and a step that fails if those tests skipped there as well. They pass.
- **A transfer to a deactivated account is refused.** All three transports
  resolved the recipient with a bare primary-key lookup, so money could be sent
  to an account that can no longer sign in and therefore can never spend it. The
  check is in the service rather than in each of the three doors, because a rule
  enforced in three places is a rule enforced in two of them a release later.

- **No shopper can mark their own order paid.** `POST
  /shop/orders/{number}/payment/confirm`, the `shopConfirmPayment` mutation and
  the `ConfirmPayment` RPC are gone from all three transports. Each authenticated
  the *shopper* and then settled the order they were being asked to pay for, so a
  checkout followed by one more request with the same token produced a `paid`
  order and reserved stock released into fulfilment -- for nothing. The verb
  survives where it belongs: the admin action, and
  `ShopService.confirm_payment(user, number)` for a gateway callback a project
  verifies a signature on for itself. Cancelling an unpaid order is still the
  shopper's, because giving up on a purchase asserts nothing about the world
  while saying money arrived asserts something only the rail can.
- **Every API route is now rate-limited**, by `config/api.py` attaching the
  limits to the `NinjaAPI` rather than to the routes -- so an endpoint added later
  is limited by having been added. Which scope applies is decided per request:
  `anon` counts unauthenticated callers by IP, `auth` counts credentials, and the
  two are disjoint so an office behind one NAT does not throttle itself. Login,
  signup, reset, token and OAuth routes get the much tighter `login` scope,
  counted by IP, which is the axis the existing per-account guess limits cannot
  see -- fifty thousand accounts tried once each trips no per-account counter.
  Staging a support attachment gets its own scope, because that request costs a
  disk. Every rate is a setting, read per request, and empty turns a scope off.
- **GraphQL requests now have a cost ceiling.** A REST caller is bounded by the
  route they picked; a GraphQL caller writes the query, and every schema here has
  a cycle in it -- a category's children are categories -- so a short document
  could ask for a cartesian product of the catalogue. Depth, alias count and
  document size are now bounded (`DJANGO_GRAPHQL_MAX_DEPTH`, `_MAX_ALIASES`,
  `_MAX_TOKENS`), checked before a resolver runs, and introspection can be
  withheld with `DJANGO_GRAPHQL_INTROSPECTION=false` for an API that is not
  public. Aliases are limited separately because they are the attack a depth
  limit cannot see: forty copies of one costly field, all at depth one.
- **`.svg` is no longer an accepted support attachment.** The allowlist was
  documented as excluding anything a browser would execute, and an SVG is a
  document rather than a picture -- it may carry `<script>`, which runs on the
  origin that serves it. A support desk is where strangers send agents files, and
  the agent clicking one is the click that turns it into a session. A deployment
  serving uploads from a separate origin can put it back through
  `DJANGO_SUPPORT_UPLOAD_EXTENSIONS`.
- **A WebSocket handshake is now checked against its origin.** Browsers do not
  apply the same-origin policy to WebSockets -- any page may ask for a socket to
  any host, and the browser sends the handshake with cookies -- and these sockets
  accept a session cookie as identity, so a page that is not ours could open a
  signed-in person's notification feed and read it. The check lives in
  `config/sockets.py`, where every socket is already routed, and follows
  `ALLOWED_HOSTS` unless `DJANGO_WEBSOCKET_ALLOWED_ORIGINS` names something else.
  A handshake carrying no `Origin` is still allowed, because that is a native or
  server-to-server client and there are no ambient credentials to borrow there.
  A modern browser's `SameSite=Lax` default already withholds the cookie, so this
  is the second lock -- which is exactly what a deployment that had to set
  `SameSite=None` to host its frontend elsewhere is missing.
- **`GET /shop/products/{slug}/related` now clamps its `limit`** through the same
  ceiling every other listing uses. It took the caller's number at its word, and
  it is public and prices every row it returns, so `?limit=1000000` was an
  unauthenticated request for as much work as somebody cared to name.

### Changed

- **An account cannot cancel a payout its rail may already be paying.** Once
  `payout_ready` has fired, cancelling would release the hold while the money
  went out -- paid twice. It is now a `409`; the rail or an operator ends it.
- **A shopper no longer names the payment provider.** `provider` is gone from
  REST checkout; every order records `manual` until a gateway says otherwise.
- **Internal notes no longer move `last_message_at`**, so a note neither
  re-sorts the client's list nor the desk queue.
- **Preview links name the page's id as well as its slug**, so a link does not
  open a different draft that later takes the same address. Links made before
  this change stopped working.

- **An app now carries its own admin, and the project carries none of it.** The
  sidebar and the dashboard used to be a list in
  `infrastructure/common/adminui.py` -- a function per app building its group,
  another per app counting its numbers -- and a `templates/admin/index.html`
  with a hard-coded block for each. Installing an app was therefore only two
  thirds of installing it, and the missing third was silent: the support desk
  shipped with a `desk_numbers` function nothing ever called. Each app now
  declares an `adminui.py` beside its `admin.py` with an optional
  `navigation(request)` and `dashboard(request)`, the same convention
  `config/graph.py` and `config/grpc.py` already use, and the project walks the
  installed apps to find them. Groups merge by title, so several apps fill one
  heading; both functions are asked per request and may return `None`, which is
  how permissions are applied -- a contributor offers a reader less rather than
  the project filtering afterwards. `index.html` draws what it is handed and
  knows no app. `tests/test_app_isolation.py` renders the front page with
  nothing enabled and with each feature app alone, so an app added tomorrow is
  covered the day it is added.
- **The support dashboard counts desk threads only.** `desk_numbers` counted
  every live `Ticket`, rooms included, so a project using the app for group and
  direct messages saw its private conversations reported as unanswered support
  waiting on an agent who is not entitled to read them.
- **A feature app no longer has to serve all four transports.** Each takes
  `DJANGO_<APP>_TRANSPORTS`, a list drawn from `rest`, `graph`, `grpc` and `ws`
  -- so `DJANGO_SUPPORT_TRANSPORTS=rest,ws` serves the desk's endpoints and its
  socket and publishes neither its GraphQL fields nor its gRPC services. Unset
  means everything the app speaks, so nothing changes for anybody who does not
  want this. A list rather than a boolean per transport, because the alternative
  is four variables per app and a fifth invented for every app the day a
  transport is added. A name the app does not publish -- `ws` on the CMS -- is
  refused at startup rather than ignored, since a deployment that quietly served
  three of the four somebody listed would leave them to find out from a client.
- **The `.env` guard can no longer be blind to the settings most likely to be
  undocumented.** It matched `os.getenv("DJANGO_...")` as text, so it saw only
  the names spelled as literals -- and reported success over any name the
  settings module *builds*, which is exactly what the new per-app transport
  lists do. It now executes `base.py` with `os.getenv` recording what it is
  asked for, so every key the project actually reads has to appear in all three
  samples however its name was spelled.
- **`DJANGO_GRPC_ENABLED=false` now actually stops serving gRPC.** The setting
  was read into `settings` and then read by nothing, so a deployment that turned
  gRPC off still registered every service against the server. It is honoured
  when serving and deliberately still ignored on the generation pass, because
  `manage.py protos` has to keep the `.proto` files in step in a project that
  never serves them.
- **The support app's README no longer claims to be self-contained.** It said it
  imported nothing from the project it could not degrade without; in fact it
  imports `infrastructure.common` unguarded in six places and will not load at
  all without it. The README now names what copying the directory really means:
  two directories, `apps/support` and `infrastructure/common`, and a list of
  what is genuinely optional.
- **The support socket admits nobody it cannot name.** A handshake carrying no
  usable credential is now closed with 1008 before any accept, which an ASGI
  server turns into a 403 on the upgrade, so a client sees a failure rather than
  a socket that opens and never speaks. There is no signing in afterwards: the
  `authenticate` and `deauthenticate` commands and the token-sniffing on every
  frame are **removed** rather than refused, and with them the signed-out branch
  every handler carried. A connection belongs to one account for its whole life.
  A client that used to connect anonymously and authenticate in a frame has to
  present its credential in the handshake instead.
- **The desk's verbs reach desk threads only.** Claim, assign, prioritise, tag
  and rate went through `visible_to`, so an agent could claim a channel into a
  queue where it was neither answerable nor closable. They go through
  `_desk_ticket` now.
- **Your list is what you are in, not what you can find.** `listed_for` is
  `visible_to` minus discovery, so the queue and a client's own thread list no
  longer carry every open channel in the building. `GET /support/channels` is
  the one listing that shows you a room you have not joined.

### Fixed

- **Races that lost updates or answered 500.** Two agents claiming one ticket,
  two first reviews, two adds of a new basket item, rejoining a club, leaving a
  club under suspension, replying while a ticket closes, and two editors saving
  one field in different languages are all locked now. Checkout locks its rows in
  primary-key order, so two baskets can no longer deadlock.
- **Cancelling an order left its payment pending and kept its coupon use**, so a
  cancelled order could still be marked paid and a limited coupon could be
  drained by placing and cancelling.
- **A frozen wallet still paid out**, through approval and operator settlement.
- **Values the database could not hold answered 500**: malformed UUIDs on every
  transport, `NaN`, `Infinity` and oversized amounts, and text longer than its
  column on PostgreSQL. They are all refused with a `4xx` now.
- **Transport gaps.** gRPC gained the wallet's `GetBalance` and `GetMethod`, the
  cms page's JSON-LD, menu children and section parents; GraphQL gained
  `shopAddress`, `notificationCount` and `clubAwardCount`; REST gained
  `GET /notifications/count`. Every paged response echoes the page it served.
- **A Redis outage failed the request that caused a notification** and dropped
  the rest of its fan-out. Publishing is robust now, and a support message is no
  longer rolled back by a notification that fails.
- **Counts and badges.** Unjoined channels no longer count towards the support
  badge; the desk statistics leave rooms out; `prune` counts notifications only;
  the club award `count` is the total rather than the page.
- **The generated project's `make check` now covers the club**, and its `.env`
  header counts six feature apps rather than four.

- **`DJANGO_WALLET_TRANSPORTS` was accepted and then ignored.** The wallet was
  never keyed in `APP_TRANSPORTS`, so `config.transports.serves` took it for an
  infrastructure app and published its GraphQL fields and gRPC services whatever
  the setting said. `check` stayed green, because the test only ran `check`. It
  is keyed now. The isolation test asks the GraphQL and gRPC registries directly
  whether a REST-only app is still in them, and `test_transports.py` fails fast
  when a feature app is missing from the mapping.
- **A misspelt rail in `DJANGO_WALLET_METHODS` switched rails off without a
  word.** The list is intersected with the rails the app knows, so `card,crd`
  quietly meant `card` and `crd` alone meant nothing could be paid. A settings
  rule now refuses a name that is not in `Method`, so `check` and preflight
  reject it at startup.
- **An account could confirm its own wallet movements, and credit itself.**
  `settle`, `fail`, `expire` and `reverse` were published to the wallet's owner
  on all three transports. Settling is where money becomes real, so two calls --
  a deposit and a settle -- put any figure a customer liked into their own
  balance; `reverse` was worse, because it needed no approval at all and turned
  a withdrawal that had really been paid out into money still in the wallet. The
  only thing standing in front of either was `requires_approval`, whose own help
  text recommends turning it off for a rail confirmed by webhook. Those four
  verbs are now published to nobody. `cancel` stays with the account, because
  giving up on a payment you started asserts nothing about the outside world.
- **A rail confirms a movement at `/api/v1/wallet/hooks/{method}`, signed.** The
  endpoint the removed verbs should always have been. HMAC-SHA256 over
  `"{timestamp}.{body}"` with a per-method secret from
  `DJANGO_WALLET_WEBHOOK_SECRETS`, compared in constant time, with the timestamp
  inside the signature so a captured confirmation cannot be replayed past
  `DJANGO_WALLET_WEBHOOK_TOLERANCE_SECONDS`. Per method, so a leaked secret
  confirms nothing on another company's rail -- checked against the movement's
  own method, not just trusted. Unsigned, wrongly signed, stale and
  not-configured all answer one `401` with one sentence. A method with no secret
  confirms nothing, which leaves a queue somebody notices rather than a door.
- **No pending withdrawal could ever be settled.** The balance re-check at
  settlement ran against `available`, which already has the pending payout
  subtracted from it, so the movement was charged for its own hold twice: a
  customer with a thousand who asked to withdraw a thousand was told "Not enough
  available: 0.0000" when the operator approved it. Only a wallet holding twice
  the amount could pay one out -- and the approval-gated path, the one this app
  recommends, is where it bit. The re-check still happens, and still refuses a
  payout whose money went while it was in flight; it just hands back the
  movement's own hold first.
- **A reference reused for a different movement is refused rather than
  swallowed.** Idempotency returned the first entry for anything carrying the
  same reference, without comparing the two requests, so a client that reused
  one asked to deposit five thousand, was answered `200`, and was credited with
  yesterday's five. The kind, the amount and the method are now compared against
  the entry the reference already wrote, and a mismatch is a `409`. A genuine
  retry -- the same request again -- still returns the same entry, which is what
  the reference is for.

- **Every wallet changelist crashed as soon as it had a row.** Three columns --
  a chain-less crypto currency, a method enabled with nothing to price, and an
  entry waiting on approval -- were drawn with `format_html` and a single
  pre-built string, which Django refuses. An empty list calls none of its column
  callables, so all three screens answered a clean 200 in the example tour and
  in every test, and would have answered `TypeError` to the first operator with
  data. They go through a `_badge` helper now, and a test opens each of this
  app's lists with rows in it.
- **Wallet amounts are written as money rather than at storage precision.**
  Amounts are stored at four decimals for the rails that quote minor units, and
  every screen printed that straight: `1250.5000 USD`, and a dashboard card
  whose whole value was `0.0000`. `money.written()` keeps every digit that is
  real and drops the padding -- `1250.50`, `99.00`, `12.3456` -- and the payouts
  card counts payouts, with what they are worth in the hint, like every other
  card on the page.
- **The preflight checks no longer kill an ASGI server that imports the
  application on its event loop.** Some of Django's own model checks open a
  cursor -- asking SQLite whether it supports `JSONField` is one -- which raises
  `SynchronousOnlyOperation` from asynchronous code, so `uvicorn --reload`, and
  therefore `make serve`, died at boot with a traceback about asynchronous
  context and nothing about settings. `config/preflight.py` now runs them on a
  worker thread whenever a loop is already running.
- **`DJANGO_SUPPORT_UPLOAD_EXTENSIONS` accepts extensions written without a
  dot.** The app compares against `.png`, so a deployment that wrote `png,jpg`
  -- the obvious way to write it -- configured an allowlist that matched
  nothing, and got a support desk that silently rejected every attachment. Both
  forms are now normalised to the one the app compares.
- **A setting that is a flag counts as unfilled when it is `False`.** The
  emptiness test listed `""`, `None`, `[]` and `{}`, so a required boolean
  passed however it was set -- which is precisely the case the new `*_ENABLED`
  requirements rest on.
- **`Ticket.readable_by` no longer hands staff a room.** It is the
  row-at-a-time answer to `TicketQuerySet.visible_to` and predated the line that
  method draws, so it still returned true for any staff account on any thread --
  a private group, a direct message between two customers, anything -- and in
  the other direction refused a non-staff account the public channel the
  queryset offers for discovery. Nothing calls it, so this was a latent trap
  rather than a live leak; in an app meant to be copied out, a helper whose
  answer is more generous than the queryset beside it is a trap wherever it
  lands. A test now asserts the two against each other for every kind and every
  account.
- **Being put into a thread now reaches the person it concerns.**
  `publish_ticket` only ever published to the thread's own channel, so somebody
  added to a thread they were not already in -- an invitation, and now every new
  group and private chat -- was the one person who never heard about it.
  `to_members` sends it to their account channel, which is where they are
  certainly listening.
- **Every feature app is now proven to work on its own**, not only alongside all
  the others. `tests/test_app_isolation.py` had covered one of the four; it is
  now parametrised over `cms`, `notifications`, `shop` and `support`, and each
  has to boot with no login app installed, install its own tables and none of
  its neighbours', and leave nothing in the schema when nobody names it. Adding
  an app to `FEATURE_APPS` is what gives it that coverage, so the app somebody
  adds next is covered the day it is added rather than the day somebody
  remembers to copy a test. Support additionally opens a ticket over HTTP and a
  socket over the same Django session in a project with no login app and no
  notification app -- the guards that make that possible were already there, and
  a guard nobody exercises is a comment.
- **The unread count is no longer permanently stuck at what you had missed.**
  The correlated subquery that annotates a thread's unread count read its
  watermark with a single `OuterRef`, which one level deep resolves against the
  *messages* rather than the tickets, matched no participant, and so counted
  every message as unread however much had been read. The badge cleared and came
  straight back.

## [2.0.0] - 2026-09-08

### Added

- **A field type now earns its own widget on the content screen.** Six types
  join the eight that were there -- `markdown`, `select`, `phone`, `url`,
  `color`, `audio` and `page` -- and each was added only because it changes what
  an editor types into: a choice is a dropdown over that field's own `options`, a
  colour opens a colour picker, a phone box opens a handset's keypad, a page
  reference is a dropdown of this site's pages, and Markdown and HTML get tall
  monospaced boxes rather than a one-line input. A type that would render like
  `text` and validate like `text` is `text` with a different label, and was not
  added.
- **A media field takes an upload as readily as an address.** `image`, `video`,
  `audio` and `file` now show an upload button beside the URL box, and a list of
  them shows a multi-file picker plus one address per line -- so building a
  gallery is one file dialogue rather than nine paste operations. Uploads go
  through Django's configured `STORAGES["default"]`, so a project on S3 gets S3
  without the CMS knowing; a file whose extension the type does not take, or
  which is over `DJANGO_CMS_MAX_UPLOAD_MB`, is refused before it reaches storage.
  The screen also shows what a media field points at now -- a thumbnail for a
  picture -- because an address in a box is not a picture and replacing pictures
  is what the screen is for.
- **`Field.options`**, the choices a `select` field is limited to. Written as
  `["small", "large"]` or as `[{"value": "sm", "label": "Small"}]` for when the
  word shown and the word stored should differ. Choices on a type that has none
  are refused rather than silently dropped: an editor who typed them onto a text
  field meant to make it a dropdown.
- **Open Graph, per page and per site.** `og_title`, `og_description`, `og_image`
  and `og_url` decide what a link becomes in a chat window, a timeline or a
  search card. They are resolved on the server -- the page's own social copy,
  then its plain meta copy, then the site's -- so four frontends do not each get
  the fallback chain slightly wrong, and `og_url` is what stops three addresses
  for one page being counted as three pages.
- **Uploaded-file settings.** `DJANGO_CMS_UPLOAD_PATH`, `DJANGO_CMS_MAX_UPLOAD_MB`,
  and the `DJANGO_MEDIA_URL` / `DJANGO_MEDIA_ROOT` pair Django serves them under
  while `DEBUG` is on.
- **The example tours the shop and every admin screen.** `examples/env.example`
  turns the third feature app on, so the built project now carries all three, and
  the walkthrough shops in it end to end: a category tree with attributes, two
  sellers competing for the buy box, a basket, an atomic checkout, an invoice and
  a settled payment. A final section signs in as a superuser and opens every
  model any installed app registered -- 56 of them across 16 app labels with this
  `.env`, walked from Django's own registry rather than from a list in the tour,
  so an app added tomorrow is covered without editing it and one that ships a
  broken changelist fails the run. The CMS page the tour builds now carries one
  field of each family, and the admin section asserts the content screen really
  renders the six widgets those types should have produced.


- **A notification is dismissable, and a read can be undone.** `NotificationReceipt`
  now holds two nullable timestamps -- `read_at` and `dismissed_at` -- rather
  than existing to mean "read". Dismissing is a per-account receipt and never a
  delete, because a broadcast belongs to everybody and one person clearing an
  announcement must not remove it from anyone else's tray; it marks the row read
  on the way out, so the badge cannot claim something the tray no longer shows.
  Undo exists on both sides: `unread` puts a row back in the badge, `restore`
  puts it back in the tray and leaves read state where it was. Every change
  answers `changed`, which is false when the row was already in that state --
  still a success, since a client that fired twice should not have to care which
  arrived first.
- **The socket does everything the endpoints do.** `list`, `get` and `count`
  read the history the socket itself never pushes, and `unread_one`, `dismiss`,
  `restore` and `dismiss_all` join the commands that were already there, so a
  client holding a connection open needs no HTTP client beside it to render its
  tray. `whoami` answers "you are nobody" rather than refusing, which is the
  useful reply to a client that has just woken up, and `deauthenticate` drops
  the account while keeping the connection and the public feed -- a shared
  browser signing out should stop seeing one person's mail without losing the
  announcements. Arguments are checked rather than coerced: `{"limit": "all"}`
  is a refusal, not a quiet fall back to the default page.
- **A badge cleared on a phone clears on the laptop.** Every state change is
  published to the account's own channel as a `state` frame carrying the action,
  the ids and the new unread count, so a second device needs no polling. A
  change that changed nothing publishes nothing.
- **Filters and a total on the history.** `level`, `audience` and
  `include_dismissed` narrow the list on all four transports, and the reply
  carries the count matching the same filters, so a client can render "showing
  20 of 47" without fetching all 47.
- **`notify_users`** sends one notification each to several accounts -- one row
  per recipient, because read state is per account and a shared row would have
  to invent a roster of who it was for. Deliberately a loop rather than
  `bulk_create`, which skips `post_save` and would therefore save every
  notification and deliver none: exactly the failure the broadcast signal exists
  to prevent.
- **Retention.** `manage.py notifications_prune` deletes notifications older
  than `DJANGO_NOTIFICATIONS_RETENTION_DAYS`, receipts included by cascade, with
  `--days` and `--dry-run`. Nothing deletes anything on its own, and with no
  window configured the command refuses rather than guessing how much history to
  remove -- deleting on a timer nobody asked for is not a default worth
  shipping.
- **A `GET` for one notification**, dismissed or not, on REST, GraphQL and gRPC:
  a link to something cleared away should open it rather than read as somebody
  else's mail.

- **`DJANGO_ENV_FILE` names the env file.** A deployment can keep several side
  by side, and a process can ask for none at all with an empty value. The
  app-isolation suite needed the second option: it builds each scenario's
  environment from nothing to exercise the *shipped* defaults, and a developer's
  own `.env` was being read back in underneath it, so those tests were quietly
  reporting on whatever that machine had enabled.
- **A `shop` feature app.** Enabled with `DJANGO_SHOP_ENABLED`, and off by
  default like every other optional app. A catalogue whose categories *declare*
  what their products are -- typed, inheritable `CategoryAttribute` rows rather
  than forty nullable columns -- with brands, tags, variants, stock, images and
  SEO. Discount campaigns are rows with a window rather than a `sale_price`
  column, so a sale ends because a clock passed a timestamp; only ever the
  single best one applies, because stacking is how a shop sells at a negative
  price. On top of that: search, filters and seven named listings computed over
  the live catalogue, hand-curated collections, one review per account with a
  moderation queue, likes, and a basket priced when it is read rather than when
  it was filled. Every shopper-facing queryset starts from the caller, so
  somebody else's basket is a `404` rather than a `403`.
- **Several sellers per product.** A product row is the primary seller's offer --
  its `seller`, `price` and `stock` -- and every other seller who can fill the
  order is a `ProductOffer` with a price and stock of its own, so a
  single-vendor shop never touches the table. What a shopper is quoted is the
  cheapest live seller *after* campaigns, with a tie going to whoever dispatches
  sooner; adding to a basket without naming one takes exactly that, so the price
  in the basket is the price that was on the page. Two sellers of one thing are
  two basket lines, and each line's stock check, order line and reservation
  follow the seller it names.
- **Orders, invoices and payment.** Checkout turns a basket into an immutable
  order in one transaction: prices, tax, the seller and the delivery address are
  copied onto it and never recomputed, stock is reserved *then* rather than at
  payment so two shoppers cannot both buy the last one, an invoice is issued with
  a number of its own, and a payment is opened to be settled. Coupons, shipping
  methods with a free-from threshold, and cancellation that releases a
  reservation exactly once. No gateway is wired up: orders are created against
  the `manual` provider and settled from the admin -- "Mark as paid" turns
  reservations into sales, "Mark as rejected" records one failed attempt and
  opens another, leaving the stock reserved for the retry. The
  `payment/confirm` endpoint is the seam a real callback is pointed at, and it
  settles through the same idempotent service method the admin action calls.
- **The shop answers over all three transports.** REST, GraphQL and gRPC are
  three translations of one service, so what "bestsellers" means, whether an
  unmoderated review is visible and which seller wins are decided once.
- **ReDoc sits beside Swagger.** `/api/redoc` renders the same schema as a
  reference to read, using the ReDoc page Django Ninja already ships. It has no
  version selector of its own -- it renders the single document it is handed --
  so each registered version is its own page at `/api/<version>/redoc`, a
  version nobody registered is a `404` naming itself rather than a router's own
  miss, and the Swagger page carries a link across that follows whichever
  document its top bar is showing.


- **A notification app, opt-in through `DJANGO_NOTIFICATIONS_ENABLED`.** Stored
  notifications addressed either to one account or to everybody, a read API, an
  admin for writing one and seeing who has read it, and a WebSocket that pushes
  new ones the moment they are created. Read state is a per-account receipt
  rather than a column, because a global notification is read by each person
  separately.
- The socket is useful before it is authenticated: connecting joins the public
  channel with no credential at all, and an `authenticate` command -- or a token
  in the handshake, as `?token=`, a `bearer` subprotocol, an `Authorization`
  header or a session cookie -- adds that account's own channel to the *same*
  connection. One socket carries both audiences.
- Every command accepts that same `token`, not only `authenticate`. A client
  holding a credential can make `{"command": "unread", "token": "..."}` its
  first frame rather than spending a round trip saying who it is first: it is
  signed in exactly as `authenticate` would have signed it in, same
  `authenticated` frame and same backlog, and then the command runs. The token
  is resolved *before* the command, so a refusal never half-happens; one naming
  a different account conflicts as it would on `authenticate`; and an absent,
  null or empty one leaves the command to meet whatever answer it would have
  met alone.
- It is a plain ASGI application rather than Channels, so `config/asgi.py` now
  routes `websocket` scopes to `config/sockets.py` and everything else to Django.
  Note that `runserver` is WSGI and will never serve it; use an ASGI server.
- Fan-out is behind a broker interface with two implementations: an in-process
  one that needs nothing installed, and a Redis one for a deployment with more
  than one worker. `manage.py check` warns while the in-process default is still
  configured, rather than leaving it to be discovered under load.
- `docs/notifications.md` -- the routes, the socket protocol, the two models and
  the setup, with the generated tables kept honest by `manage.py authdocs`.

- **The Swagger page authorises itself for a staff member already signed into the
  admin.** Under every token mode but `none` the API reads `Authorization` and
  ignores cookies, so an admin session got a `401` from "Try it out" and the
  reader had to go and mint a token by hand. `POST /auth/token/from-session`
  turns that session into a real credential -- through the same
  `issue_credentials` every login uses, into the same tables, with the same
  revocation story -- and the docs page fills **Authorize** in with it on load.
  Unlike the social `/exchange` beside it, the session is *not* consumed: being
  logged out of the admin for opening the documentation would be a poor trade.
  It is staff-only, it is recorded in the audit trail as a login with the method
  `admin_session`, and `DJANGO_AUTH_SESSION_TOKEN_FOR_STAFF=false` unpublishes
  the route rather than leaving it to answer `403` -- nothing should document a
  bridge it will refuse to walk. Every refusal leaves the page as it was.
- `infrastructure/common/responses.py` -- the envelope, the `ResponseTitle` enum
  and the English gloss for each member, the renderer that wraps outgoing bodies,
  and the rewrite that makes the published OpenAPI document say so.
- `docs/responses.md` -- the response contract, every title and what it means,
  and how to raise a failure that carries one. A test fails if a title is missing
  from the page or has no description.
- `tests/test_example_project.py` -- the example project as a test app. It
  builds the project, checks that every app the `.env` names is installed, runs
  the project's own suite (the `notes` tests included), replays the walkthrough,
  and fails if the migration stops matching its model. Marked `slow`, so
  `pytest -m "not slow"` is still the fast loop.
- `make example` builds the example project from the current template and tours
  it.
- **`apps/cms` -- a content system for a site whose pages change more often than
  its code.** Pages hold sections, sections hold typed fields, and every value is
  translatable. Three public read endpoints -- `/cms/pages`, `/cms/site` and
  `/cms/pages/{page_name}` -- serve one language each, chosen from `?language=`,
  then `Accept-Language`, then `CMS_LANGUAGES[0]`, and falling back rather than
  returning holes. A field's `type` describes one item and `multiple` says how
  many, so there is no `image_list` next to `image`; values are normalised to one
  canonical shape per type on the way in, so a client never has to handle
  "sometimes a string, sometimes an object". Translations live in the row as
  `{language: value}` rather than in a column per language, so adding a language
  is a settings change.
- **A content screen built for editors rather than developers.** Structure --
  pages, sections, fields -- stays superuser-only in the ordinary Django admin,
  while *Pages -> Edit content* renders one page in one language, section by
  section, with the widget each type deserves. It asks for `cms.change_field`,
  so a site editor can be given exactly it; language tabs switch languages, and a
  second language starts empty so that saving cannot silently declare the default
  language's copy to be a translation of itself.
- `DJANGO_CMS_LANGUAGES` -- the languages content may be written in. Deliberately
  not Django's `LANGUAGES`, which names every language it ships a translation
  for.
- The app ships in the generator's template as well as in this repository, so a
  new project has it installed and registered at v1 from its first migration.
  Deleting `src/apps/cms` and its registry entry is all it takes to opt out.
- `docs/cms.md` -- the routes, the field types and their canonical values, the
  two admin screens and who each is for.
- **The admin is themed with [Unfold](https://unfoldadmin.com), everywhere.**
  Every model this project registers uses Unfold's `ModelAdmin` and inlines --
  Django's own `Group` admin included, re-registered so it is not the one
  unstyled page in a themed application. `unfold` sits ahead of
  `django.contrib.admin` in `INSTALLED_APPS`, which is the whole installation: a
  template is found in app order, and behind the admin it themes nothing. A test
  asserts that ordering.
- **A dashboard instead of a list of models.** The admin's front page leads with
  the numbers that change what somebody does next: pages, sections and fields,
  how much of each language is written, how many *required* fields are still
  empty, and this week's sign-ins with a success rate. Every block is
  permission-checked and every block is absent -- not empty -- when its app is
  not installed.
- **A sidebar built from the deployment rather than from a list.** Navigation is
  grouped into Overview, Content, People, Credentials and Audit, and assembled
  per request from the apps that actually registered, so a project running only
  password login has no Credentials group and no `NoReverseMatch` on first load.
  Every item carries a permission check: an editor with `cms.change_field` sees
  Content and nothing else.
- An environment badge on `DEBUG`, two-line list cells, coloured labels for
  status, role and field type, dropdown and radio filters, and unsaved-change
  warnings on the pages where losing an edit costs an afternoon.
- The CMS content screen is rebuilt on Unfold's layout, card component and
  widgets, so a date there opens the admin's own picker and a boolean is the
  admin's own switch.
- `docs/admin.md` -- what is different, the three callbacks that make it dynamic,
  and how to add a model or a card without it looking bolted on.
- **The CMS is opt-in, like every other app here.** `DJANGO_CMS_ENABLED=true`
  installs it, publishes its five routes on every registered API version and
  gives it an admin; unset, a project carries no CMS tables, no CMS routes and
  never imports the package. It is no longer an entry in `api_registry.json` --
  that file is for feature APIs a project scaffolds itself -- but a pair of
  settings next to the login methods, which is where a reader already looks to
  find out what is switched on. Its tests bow out of collection when it is off,
  so a project that does not want it still has a green suite.
- **The CMS became a complete, portable app rather than a sketch.** It now
  imports nothing from the project around it: refusals are Django Ninja's own
  `HttpError`, the languages setting defaults itself, and `apps/cms/theme.py`
  resolves the admin theme with Django's own behind it -- so the directory can be
  copied into any Django project, or deleted from this one, and neither leaves a
  hole. `apps/cms/README.md` is that guide.
- **Publishing.** A page is a draft until somebody publishes it, and publishing
  may carry a date, so a page can go live on its own. Drafts are 404s. A
  **preview link** shows one anyway: a signed token that names one page and
  expires, so the person who asked for the change can read it on their phone
  without an account, and one link does not open every unpublished page.
- **A library of shared sections.** A section that belongs to no page can be
  placed on many, with its own position and its own switch per page -- which is
  what a footer actually is. Copying one onto each page instead is what leaves
  five almost-identical footers behind. The API sorts a placed section in with
  the page's own and marks it `"shared": true`.
- **Menus**, because navigation is content: adding a page to the header should
  not be a deployment. An entry points at a page -- stored as the page, so
  renaming its slug moves the menu with it -- or at any other address, nested one
  level, with translated labels. Served by `/cms/menus` and `/cms/menus/{name}`.
- **`cms_export` and `cms_import`.** Content is the part of a deployment least
  likely to exist anywhere else, and a database dump is not an answer. The export
  is content keyed by slug: it seeds an environment, reads as a diff in a pull
  request, and imports back by matching slugs -- so a re-run changes nothing and a
  staging export against production edits the pages that exist. Every row is
  validated on the way in, inside one transaction, and `--prune` is a flag
  because deleting what a file omits is not what anybody wants by accident.
- The admin grew with it: publish and unpublish actions, a state label that tells
  scheduled from draft, the preview link on the page it belongs to, shared
  sections placed inline, a content screen for a library section of its own, and
  menus with their entries inline. Shared bands are badged wherever they appear,
  so nobody edits nine pages thinking they are editing one.
- **Duplicate as a draft.** The second page of a kind that already exists is the
  commonest page anybody makes; this copies its sections, its fields, every
  language of every value and its shared placements -- and never its published
  state, because the copy arrives holding text nobody has reviewed. Shared
  sections are placed again rather than copied, which is the point of them.
- A field filter for "required, still empty", the list an editor actually works
  from; **Edit content** on sections as well as pages, since a shared section has
  no page to be reached from; a clickable preview link; and the page's state,
  preview and structure links across the top of its content screen.
- A menu entry pointing at a page nobody has published is left out of the API
  rather than served as a link to a 404 -- which is what a menu written before
  its page goes live would otherwise be, and it is written first almost every
  time.
- **A documentation page for every app, and a test that says so.** `common` and
  `cms` had no page of their own -- the foundation every project carries and the
  one optional app, both undocumented -- and `notifications` had none either. All
  three now have one, with their routes, models, admin and settings tables
  generated from the code like every other page. A new test asserts the generator
  knows about every app this repository ships, so the next one cannot be
  documented by omission.
- `docs/notes.md` documents the example feature app: one model served at two API
  versions, ownership enforced in the queryset, and 404 rather than 403 for
  somebody else's row. Hand-written, because it is installed in the example
  project rather than in this one.
- The docs index opens with a table of every app by category, and the generator
  now finds mounted routers by convention -- any `*_ROUTERS` setting, plus the API
  registry -- instead of by a hard-coded list that quietly documented a new app as
  publishing no routes.
- An app that cannot import `AppSettings` without dragging the project along --
  which is any app meant to be copied elsewhere -- can declare `settings_docs` on
  its `AppConfig` instead: plain rows that document its settings without
  validating them. The CMS uses it.
- The walkthrough tours it: an editor's rows written straight into the ORM, then
  the same page read back over HTTP in English and in Persian, showing a missing
  translation falling back rather than leaving a hole.

- **A sitemap, generated rather than kept.** `GET /api/v1/cms/sitemap.xml` lists
  every live page using exactly the publishing rule the read API uses, so a draft
  and a page dated for next Tuesday are absent for the same reason they are
  absent everywhere else and there is no second definition of "live" to drift. A
  hand-kept `sitemap.xml` is wrong the moment anybody publishes. What an editor
  controls is the handful of judgements a generator cannot make: whether to
  publish one at all, what address the pages hang off, how often a crawler should
  come back, and -- per page, via `in_sitemap` -- whether a live page has any
  business in a search index at all. The XML is nine tags built by hand rather
  than through Django's `sitemaps` framework, which wants a `Site` row, a
  template loader and a URLconf entry this app is meant to survive without.
- **Every page as schema.org JSON-LD.** Open Graph decides what a link looks like
  when somebody shares it; this decides what a search engine understands the page
  to *be*, which is the difference between a blue link and a result carrying a
  site name, a breadcrumb and a logo. Generated from what the CMS already holds,
  because asking an editor to keep a JSON-LD block current is asking them to
  maintain a second copy of the title, description and address in a syntax where
  a missing brace is invisible until a crawler drops the document. It is a
  `@graph` of three linked nodes -- the `WebPage` `isPartOf` the `WebSite`, which
  is `publisher` of the `Organization` -- so a page points at its site instead of
  restating it.
- **A calendar of what running the site requires.** `SiteEvent` is the other half
  of a CMS: the domain that expires, the certificate that lapses, the campaign
  that starts on the first, the price list to check before the new year. It is a
  model rather than a calendar invitation because the person who has to act on it
  is looking at this admin, not at that calendar. A reminder is a *lead time*
  rather than a second date -- "tell me two weeks before" survives the date
  moving, and these dates move constantly -- and `repeats_yearly` is there
  because most of them are annual by nature, which is otherwise a row that goes
  stale the day after it fires and is either deleted, losing the history, or left
  to nag forever.
- **An order does not stop at "paid".** `carrier`, `tracking_number`,
  `tracking_url` and `shipped_at` on the order, and an `OrderEvent` history
  beside it, so "where is it" is answered from the order rather than from an
  email somebody sent. Every step is a row with a timestamp and an optional note,
  and who took it stays the shop's business rather than the shopper's.
- **A delivery address book.** Saved addresses per account, one of them the
  default, over all three transports: list, read, add, patch, set-default and
  remove. Every queryset starts from the caller, so somebody else's address is a
  `404`. Setting a default clears the previous one in the same transaction rather
  than leaving two, and an address referenced by a placed order is never rewritten
  by an edit -- the order copied what it needed.
- **Coupons and shipping, costed against the basket that asked.**
  `POST /api/v1/shop/cart/coupon` answers what a typed-in code is worth here and
  now, or why it is worth nothing, in one shape rather than a `400` -- a checkout
  page asks on every keystroke. A coupon is a percentage or an amount with a
  minimum subtotal; a shipping method quotes both its list `price` and the `cost`
  for this basket, because "free over 50" is only meaningful beside one and a page
  printing the list price would charge a different number a screen later.
- **Which size, from whom.** A product sold in variants asks three questions at
  once and the product page now answers all three. `variant_attributes` carries,
  per axis, the values this product is actually made in -- drawn from the variants
  that exist rather than the category's whole list, but ordered by that list, so
  every product in a category prints its sizes S, M, L -- each saying whether it
  can still be pressed and which variants answer it. That is what lets a picker
  grey a sold-out size out without every storefront deriving availability
  slightly differently. Each variant carries its own `sellers`, a `seller_count`,
  the shop's own `stock` and every seller's `total_stock`: a page with only the
  first prints "out of stock" over a size three other shops are holding.
- **A shop section on the admin dashboard.** Ordered the way a shopkeeper's day
  is rather than the way the models are -- what needs doing above what is designed
  once and edited rarely, and the records nobody edits collapsed at the bottom,
  because they are read after something went wrong rather than as part of the
  work.

### Changed

- **A URL field accepts an address on this site.** `/media/cms/uploads/…` and
  `/about-us` are URLs as far as a CMS is concerned -- it has to be, since the
  first is what this app's own upload button produces. Protocol-relative `//host`
  is still refused: it looks internal and points somewhere else.
- **A phone number written the way a country writes it is accepted.**
  `(020) 7946 0958` was refused before, which would have pushed the editor into a
  text field where the type says nothing at all.


- **Every JSON response now arrives in one envelope.** A body used to be the
  payload at the top level on success and `{"detail": "..."}` on failure, which
  is two shapes to parse and a third -- Django Ninja's raw pydantic list -- for a
  body that did not validate. All three are now
  `{errors, data, isSuccess, statusCode, title, description}`. `title` is a
  member of a fixed enum (`INVALID_CREDENTIALS`, `CODE_EXPIRED`, `TOKEN_REUSED`,
  ...), so a client can key its own translations off it rather than showing an
  English sentence to every user; `description` is the developer-facing gloss and
  is not translated. **Breaking for clients**: what was at the top level is now
  under `data`, and an error's `detail` is now `description` and `errors[0]`.
- The wrapping happens in a renderer rather than in each endpoint, so a view
  returns its own schema as before and a feature app added with `startapi` is
  enveloped from its first request. The published OpenAPI document is rewritten
  to match, so `/api/docs` and any generated client see the envelope and get
  `ResponseTitle` as an enum.
- Django Ninja's own refusals are enveloped too: a missing credential, a `404`,
  and a body that fails validation -- whose pydantic errors are flattened into
  one sentence per field in `errors`.

- **`examples/` is now one example project, generated by the package.** It used
  to be a script that imported this checkout's `src/` and a feature app nothing
  ran. `examples/build.py` now calls the same `create_project` the
  `django-ninja-starter` command calls -- an installed copy of the package when
  there is one, so CI points it at the freshly built wheel -- copies
  `examples/env.example` in as the project's `.env`, registers the `notes`
  feature app at v1 and v2 through the project's own `startapi`, and migrates.
  `examples/walkthrough.py` tours that project in a child process rather than
  this repository, so it is the published output that has to answer.
- The tour covers the feature app and every registered API version: notes across
  v1 and v2, and both OpenAPI documents instead of only v1's.
- The example's `.env` turns both shipped feature apps on as well, so the tour
  now walks the CMS -- a page of typed fields in two languages, a shared section,
  a menu and a draft behind a signed preview link -- and the notifications app,
  over HTTP *and* over its WebSocket. The socket is driven by calling the
  project's own `config/sockets.py` with the two queues an ASGI server would
  supply, so it needs no uvicorn and no open port. That also means the tour runs
  against a shared in-memory database rather than a private `:memory:`, since the
  consumer reaches the ORM from a worker thread.


- **A one-sided settings bound reads as one.** The generated settings tables
  wrote `Range 0–None` for a requirement with a minimum and no maximum; they now
  say "0 or more".

- **Availability is one rule in one place.** Three tables carry a `stock` column
  and they are not alternatives: the product row is the primary seller's shelf, a
  variant's is that size in that colour, an offer's is somebody else's warehouse.
  `pricing.shelf`, `can_fill`, `total_stock` and `is_available` are now how every
  payload, the basket's "can this still be filled" and the checkout's stock check
  ask about them, most specific winning exactly as the price does. They had each
  written the comparison out separately and disagreed: one ignored backorders,
  another ignored whether the product was counted at all.
- **A variant product's page lists the other sellers.** It listed none. The offers
  it published were filtered to those naming no variant, and a product sold in
  variants has none -- so a shirt with three other shops holding it claimed to be
  sold by this one alone.
- **Only a choice or a colour can distinguish variants.** Free text could before.
  An option is the key a shopper picks by, so "Red" and "Red " were two variants,
  two shelves and one picker offering the same colour twice. **Breaking**: a
  category attribute that is both free text and marked as distinguishing variants
  no longer validates, and has to be changed to a choice.

### Removed

- **Meta keywords.** Nothing has ranked on that tag for well over a decade, and a
  box editors dutifully fill in that nothing reads costs them time on every page
  they write. `Page.keywords` and `SiteSettings.keywords` are gone from the
  models, from all four transports and from the export format; Open Graph is what
  replaces them.

### Fixed

- **A scaffolded API version came out of `startapi` failing the project's own
  `make check`.** Two blank lines before `router = Router()` where isort wants
  one -- it is an assignment, not a definition -- and a test assertion pre-split
  across three lines that `ruff format` collapses because it fits. A generator
  that writes code its own checks reject is a generator whose first instruction
  to a new project is "now fix what I just wrote".
- **The wheel smoke test never compiled the protos it then type-checked.** CI
  scaffolds an app and runs `make check` on it; `startapi` writes a gRPC service
  whose stubs `manage.py protos` produces, and prints exactly that. The step was
  missing, so mypy failed on an import of a module nothing had generated yet.
- **The site settings form was missing every input it existed for.** Its
  per-language boxes were added in the form's `__init__`, so they never reached
  `base_fields` -- and the admin builds its layout from `base_fields`. The page
  rendered, saved, and showed the logo and the JSON columns while the site name
  and tagline were simply absent. They are declared on a per-request subclass
  now, and grouped into fieldsets.
- **The CMS content screen's date picker never opened.** The admin's date widget
  needs the translation catalogue and `core.js`, both of which a change form
  provides and a custom page does not, so `calendar.js` threw on load and the
  field rendered as a plain box. Both are included now, and the timezone note the
  same script injects is positioned against its own field rather than floating in
  the corner of the card.
- **`/api/docs` rendered "No API definition provided" and fetched nothing.** The
  page carries a `urls` list so its top bar can switch between registered API
  versions, but that list is read by Swagger UI's *topbar*, which ships in the
  standalone preset -- a second script, and `layout: "StandaloneLayout"`. Django
  Ninja's CDN page loads neither, so nothing consumed the list and no document
  was ever requested: a 200 in the log, an empty page in the browser, and no
  error to connect the two. `infrastructure/common/docs.py` now renders a page
  that loads the preset and asks for that layout. A test asserts all three
  settings together, since the old one asserted only the list and passed
  throughout.
- **A checkout could not complete when a product carried tax.** `tax_total` and
  `total` reached their columns with more decimal places than the field holds --
  a `Decimal` division produces as many as the arithmetic implies -- and the
  write was refused rather than rounded. Money is now quantised to the cent per
  line and then summed, which is also how an invoice adds up.
- **Stock never moved.** The decrement assigned an `F()` expression and saved,
  but every write in the shop runs `full_clean`, which cannot validate an
  expression; it is one `update` statement now, which is also what makes it safe
  against a second checkout running at the same time.
- **A discount arrived blank over gRPC.** The price serialiser read flattened
  `discount_*` keys from a payload that nests them, so `is_discounted` was true
  while the campaign's name, value and end date were all empty.
- **Filtering by an attribute was a 500 on SQLite**, which is what this starter
  ships with: the JSON `contains` lookup it used is unsupported there. Values
  are now normalised the way the write side normalises them and matched exactly,
  with multi-choice membership done as a substring match on the encoded value.
- **A category's product count read as `null` rather than `0`** when it had none
  of its own, which is indistinguishable from "counts were not requested".


- **`/graphql` answered a browser with a `404` in development.** The in-browser
  editor is meant to follow `DEBUG`, and its default was written as
  `str(DEBUG)` in `base` -- where `DEBUG` is always `False`, since
  `development.py` raises it only after that line has run. So the editor was off
  in the one place it is wanted, and Strawberry answers a browser `GET` with a
  `404` when it has no editor to render, which is a confusing way to be told a
  setting did not take. `development.py` now turns it on itself, and both
  settings modules are asserted rather than reasoned about.
- `DJANGO_GRAPHQL_ENABLED`, `DJANGO_GRAPHQL_GRAPHIQL`, `DJANGO_GRPC_ENABLED` and
  `DJANGO_GRPC_PORT` were in neither `.env.example` nor the README's table.
  `DJANGO_GRAPHQL_GRAPHIQL` ships commented out on purpose: written out with a
  value, copying the example into a `.env` is what would turn the editor back
  off.

## [1.0.0] - 2026-08-26

### Added

- **The project owns its user model.** An `accounts` app ships installed and
  migrated from the first migration, because every table here points at
  `AUTH_USER_MODEL` and swapping that in later is a migration nobody wants. It
  brings a unique email, a profile the login flows fill in, and a `/users`
  router mounted ahead of the auth ones. `DJANGO_AUTH_USER_MODEL` still lets a
  project substitute its own model.
- The login paths now feed that profile what they learn. Email code and magic
  link confirm the address they just proved; OAuth fills in display name and
  avatar where the person has not already set them -- filling blanks rather
  than overwriting an answer they gave.
- `examples/` -- a walkthrough of the assembled project, and a feature app
  showing what a versioned router looks like beside it.
- Isolation tests that boot the project with one app enabled at a time, in a
  fresh interpreter, and sign somebody in. The main suite runs with everything
  on, which is the one configuration nobody deploys.
- Interoperability tests proving a credential from any method is accepted by
  every protected endpoint, that ending one session closes all of them, and that
  a second factor enrolled through one method gates the others too.
- The published project URLs are pinned to the git remote, so a fork is told to
  update its metadata rather than quietly publishing links to another repository.

### Changed

- **The token mode now defaults to issuing tokens.** Left unset,
  `DJANGO_AUTH_TOKEN_MODE` follows `DJANGO_OAUTH_MODE` when that names one, and
  is otherwise `rotation` as soon as anything signs users in. Enabling only a
  login method previously fell through to `none`, which handed back a session
  cookie and an empty `access_token` -- a working login and an unusable API. A
  project that wants Django sessions now asks for `none` explicitly. The active
  mode's app is installed for you, so a login method no longer has to be paired
  with `DJANGO_OAUTH_MODE` by hand.
- `POST /auth/password/change` answers **400**, not 401, when `current_password`
  is wrong. The caller is authenticated -- that is how they reached the endpoint
  -- and 401 would send a client that refreshes on 401 round a loop renewing a
  perfectly good token over a typo.
- A challenge subject that is not a usable primary key now reads as "no such
  account" rather than raising. Subjects come out of the challenge store as
  strings while the primary key is a UUID, and an unguarded `filter(pk=...)`
  crashes on the mismatch instead of reporting a failed lookup.
- The distribution version is single-sourced from the package, so `--version`
  and the published metadata cannot drift apart.

## [0.2.0] - 2026-08-25

### Added

- **Signed credentials.** Every login, signup, magic-link redemption and
  second-factor completion returns a JWT. The credential row's handle survives
  as the token's `jti`, so a forged or expired token is rejected without a query
  while revocation stays immediate. HS256 works from `DJANGO_SECRET_KEY` alone;
  `RS*`/`ES*` requires a real key pair and the system checks insist on it.
- **Token endpoints.** `/auth/token/refresh`, `/auth/token/revoke`,
  `GET /auth/token/sessions` and `DELETE /auth/token/sessions/{id}`, mounted at
  the same prefix whichever token mode is active. Rotation spends its refresh
  token and returns a successor, ending the family and filing a reuse event if a
  spent token comes back; session mints another access token against the same
  server-side session; sliding pushes the idle deadline out.
- **Declared settings contracts.** Each optional app states on its `AppConfig`
  the settings it cannot work without, and one system check reads them all.
  Enabling an app is what activates its requirements, so a deployment is told
  what the apps *it turned on* still need. Message ids are the app label plus the
  setting, so one nag can be silenced without silencing a family.
- **Real admin for every app.** Audit tables are read-only, credential tables
  gain a revoke action, and stored secrets are excluded from every form.
- **Per-app documentation** under `docs/`, covering routes, models, admin, setup
  and usage for each login method, second factor, provider and token mode.
- **Feature extras** in the generated project: `oauth`, `redis`, `totp` and
  `all`, so a project that only wants password login does not ship an HTTP client
  and a Redis driver it never opens.

### Changed

- The eight `oauth_*` apps now live under one `infrastructure/oauth/` package,
  mirroring how `infrastructure/auth/` is laid out. Every Django app label is
  unchanged, so no migration, model lookup or `related_name` moved with the code.
- `AuthError` is now an `ApiError` from `infrastructure/common/errors.py`, shared
  with the token endpoints so both halves of the layer render failures the same
  way.
- The `redis` driver is imported when the Redis challenge store is first opened
  rather than at module import, which is what makes it optional.
- Checks that a per-setting declaration subsumes have been removed from
  `auth/core/checks.py` and `oauth/core/checks.py`. What remains is what one
  declaration cannot answer: whether the token mode has its app, whether the SMS
  second factor has real delivery, Apple's HTTPS-only callback, Microsoft's
  tenant format, and the signing setup.

### Fixed

- A refresh-token reuse event and the family revocation that accompanies it were
  written inside the transaction that then raised to report the theft, so both
  were rolled back. Detection stays under the row lock; acting on it happens once
  the block has unwound.
- The OAuth callback binds a pending attempt to the browser that started it,
  rejects a profile carrying no subject identifier, clips provider-supplied
  fields to their column widths, clears stored tokens when a provider stops
  returning them, and follows the currently configured Microsoft tenant rather
  than the one loaded at first import.
- Two stale admin column references that would have been a 500 on a page nobody
  visits until they need it.
- The repository's own `.env.example` was missing the whole `DJANGO_AUTH_*` block
  the template had already gained.

## [0.1.0] - 2026-08-24

### Added

- Initial release: the Django Ninja starter template, the project generator CLI,
  versioned APIs from a declarative registry, and configurable OAuth providers
  with sliding, session and rotation token modes.
