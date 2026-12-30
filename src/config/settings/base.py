import os
import re
from decimal import Decimal
from importlib.util import find_spec
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from infrastructure.common.registry import registered_app_configs

BASE_DIR = Path(__file__).resolve().parents[3]
# `DJANGO_ENV_FILE` names the file, so a deployment can keep several side by
# side, and -- set to an empty string -- so a process can ask for none at all.
# A test that builds its environment from nothing needs that second option:
# without it a developer's own `.env` would be read back in and the process
# would be configured by whatever happens to be on this machine.
_ENV_FILE = os.environ.get("DJANGO_ENV_FILE", ".env")
if _ENV_FILE:
    load_dotenv(BASE_DIR / _ENV_FILE)

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "unsafe-development-key")
DEBUG = False
ALLOWED_HOSTS = [
    host.strip() for host in os.getenv("DJANGO_ALLOWED_HOSTS", "").split(",") if host.strip()
]

# The account model everything else resolves to. Swapping it is supported --
# AUTH_USER_MODEL is what every table references -- but doing so means taking
# over the profile relation the login flows enrich.
ACCOUNTS_APP = "infrastructure.accounts.apps.AccountsConfig"
AUTH_USER_MODEL = os.getenv("DJANGO_AUTH_USER_MODEL", "accounts.User")
ACCOUNTS_DEFAULT_LOCALE = os.getenv("DJANGO_ACCOUNTS_DEFAULT_LOCALE", "en-us")
ACCOUNTS_DEFAULT_TIMEZONE = os.getenv("DJANGO_ACCOUNTS_DEFAULT_TIMEZONE", "UTC")
# Swagger groups its operations by tag and prints the description under the
# group heading, so both are declared here, beside the router they belong to. A
# router whose app is not installed contributes neither, which is what keeps the
# document's tag list to the apps this deployment actually publishes.
ACCOUNT_ROUTERS = [
    {
        "prefix": "/users",
        "router": "infrastructure.accounts.rest.api.router",
        "tag": "Users",
        "description": (
            "The account every login resolves to, and the profile the login "
            "flows enrich as they learn things."
        ),
    }
]

OAUTH_MODE = os.getenv("DJANGO_OAUTH_MODE", "none").lower()
OAUTH_MODE_APPS = {
    "none": [],
    "sliding": ["infrastructure.oauth.sliding.apps.OAuthSlidingConfig"],
    "session": ["infrastructure.oauth.session.apps.OAuthSessionConfig"],
    "rotation": ["infrastructure.oauth.rotation.apps.OAuthRotationConfig"],
    "all": [
        "infrastructure.oauth.sliding.apps.OAuthSlidingConfig",
        "infrastructure.oauth.session.apps.OAuthSessionConfig",
        "infrastructure.oauth.rotation.apps.OAuthRotationConfig",
    ],
}
if OAUTH_MODE not in OAUTH_MODE_APPS:
    raise ImproperlyConfigured(
        "DJANGO_OAUTH_MODE must be one of: none, sliding, session, rotation, all"
    )
OAUTH_PROVIDER_APPS = {
    "google": "infrastructure.oauth.google.apps.OAuthGoogleConfig",
    "apple": "infrastructure.oauth.apple.apps.OAuthAppleConfig",
    "microsoft": "infrastructure.oauth.microsoft.apps.OAuthMicrosoftConfig",
    "github": "infrastructure.oauth.github.apps.OAuthGitHubConfig",
}
OAUTH_PROVIDERS = list(
    dict.fromkeys(
        provider.strip().lower()
        for provider in os.getenv("DJANGO_OAUTH_PROVIDERS", "").split(",")
        if provider.strip()
    )
)
unknown_oauth_providers = set(OAUTH_PROVIDERS) - OAUTH_PROVIDER_APPS.keys()
if unknown_oauth_providers:
    raise ImproperlyConfigured(
        f"Unknown DJANGO_OAUTH_PROVIDERS: {', '.join(sorted(unknown_oauth_providers))}"
    )
OAUTH_CORE_APP = "infrastructure.oauth.core.apps.OAuthCoreConfig"
OAUTH_INSTALLED_APPS = []
if OAUTH_MODE != "none" or OAUTH_PROVIDERS:
    OAUTH_INSTALLED_APPS.append(OAUTH_CORE_APP)
OAUTH_INSTALLED_APPS.extend(OAUTH_MODE_APPS[OAUTH_MODE])
OAUTH_INSTALLED_APPS.extend(OAUTH_PROVIDER_APPS[provider] for provider in OAUTH_PROVIDERS)

# Written out rather than title-cased from the provider name, because `.title()`
# spells GitHub "Github" -- and the tag is the group heading a reader sees, next
# to an admin that spells it correctly.
OAUTH_PROVIDER_TAGS = {
    "google": {
        "tag": "OAuth - Google",
        "description": "Sign in with Google. OIDC, so the profile comes out of the ID token.",
    },
    "apple": {
        "tag": "OAuth - Apple",
        "description": (
            "Sign in with Apple. The callback is a cross-site form POST, and the "
            "name arrives once, on the first sign-in only."
        ),
    },
    "microsoft": {
        "tag": "OAuth - Microsoft",
        "description": (
            "Sign in with Microsoft. The tenant this deployment names decides who "
            "may sign in at all."
        ),
    },
    "github": {
        "tag": "OAuth - GitHub",
        "description": (
            "Sign in with GitHub. Not OIDC, so the profile is fetched over REST "
            "after the token is exchanged."
        ),
    },
}
OAUTH_PROVIDER_ROUTERS = [
    {
        "prefix": f"/oauth/{provider}",
        "router": f"infrastructure.oauth.{provider}.rest.router",
        **OAUTH_PROVIDER_TAGS[provider],
    }
    for provider in OAUTH_PROVIDERS
]
OAUTH_PROVIDER_CONFIG = {
    "google": {
        "client_id": os.getenv("GOOGLE_OAUTH_CLIENT_ID", ""),
        "client_secret": os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", ""),
        "redirect_uri": os.getenv("GOOGLE_OAUTH_REDIRECT_URI", ""),
        "scopes": os.getenv("GOOGLE_OAUTH_SCOPES", "openid email profile").split(),
    },
    "apple": {
        "client_id": os.getenv("APPLE_OAUTH_CLIENT_ID", ""),
        "team_id": os.getenv("APPLE_OAUTH_TEAM_ID", ""),
        "key_id": os.getenv("APPLE_OAUTH_KEY_ID", ""),
        "private_key": os.getenv("APPLE_OAUTH_PRIVATE_KEY", ""),
        "redirect_uri": os.getenv("APPLE_OAUTH_REDIRECT_URI", ""),
        "scopes": os.getenv("APPLE_OAUTH_SCOPES", "name email").split(),
    },
    "microsoft": {
        "client_id": os.getenv("MICROSOFT_OAUTH_CLIENT_ID", ""),
        "client_secret": os.getenv("MICROSOFT_OAUTH_CLIENT_SECRET", ""),
        "redirect_uri": os.getenv("MICROSOFT_OAUTH_REDIRECT_URI", ""),
        "tenant": os.getenv("MICROSOFT_OAUTH_TENANT", "common"),
        "scopes": os.getenv(
            "MICROSOFT_OAUTH_SCOPES", "openid email profile offline_access"
        ).split(),
    },
    "github": {
        "client_id": os.getenv("GITHUB_OAUTH_CLIENT_ID", ""),
        "client_secret": os.getenv("GITHUB_OAUTH_CLIENT_SECRET", ""),
        "redirect_uri": os.getenv("GITHUB_OAUTH_REDIRECT_URI", ""),
        "scopes": os.getenv("GITHUB_OAUTH_SCOPES", "read:user user:email").split(),
    },
}
AUTH_METHOD_APPS = {
    "password": "infrastructure.auth.password.apps.AuthPasswordConfig",
    "email_code": "infrastructure.auth.email_code.apps.AuthEmailCodeConfig",
    "sms_code": "infrastructure.auth.sms_code.apps.AuthSmsCodeConfig",
    "magic_link": "infrastructure.auth.magic_link.apps.AuthMagicLinkConfig",
}
AUTH_METHODS = list(
    dict.fromkeys(
        method.strip().lower()
        for method in os.getenv("DJANGO_AUTH_METHODS", "").split(",")
        if method.strip()
    )
)
unknown_auth_methods = set(AUTH_METHODS) - AUTH_METHOD_APPS.keys()
if unknown_auth_methods:
    raise ImproperlyConfigured(
        f"Unknown DJANGO_AUTH_METHODS: {', '.join(sorted(unknown_auth_methods))}"
    )
AUTH_SECOND_FACTORS = list(
    dict.fromkeys(
        factor.strip().lower()
        for factor in os.getenv("DJANGO_AUTH_SECOND_FACTORS", "").split(",")
        if factor.strip()
    )
)
SUPPORTED_SECOND_FACTORS = {"totp", "sms", "email", "recovery"}
unknown_second_factors = set(AUTH_SECOND_FACTORS) - SUPPORTED_SECOND_FACTORS
if unknown_second_factors:
    raise ImproperlyConfigured(
        f"Unknown DJANGO_AUTH_SECOND_FACTORS: {', '.join(sorted(unknown_second_factors))}"
    )
if AUTH_SECOND_FACTORS and not AUTH_METHODS:
    raise ImproperlyConfigured(
        "DJANGO_AUTH_SECOND_FACTORS requires at least one DJANGO_AUTH_METHODS entry"
    )
AUTH_INSTALLED_APPS = []
if AUTH_METHODS or AUTH_SECOND_FACTORS:
    AUTH_INSTALLED_APPS.append("infrastructure.auth.core.apps.AuthCoreConfig")
AUTH_INSTALLED_APPS.extend(AUTH_METHOD_APPS[method] for method in AUTH_METHODS)
if AUTH_SECOND_FACTORS:
    AUTH_INSTALLED_APPS.append("infrastructure.auth.twofactor.apps.AuthTwoFactorConfig")

# As with the providers above: spelled out, because title-casing `sms_code`
# produces "Sms Code" and the app's own verbose name does not.
AUTH_METHOD_TAGS = {
    "password": {
        "tag": "Auth - Password",
        "description": (
            "Sign up and sign in with a password, change it, and recover a "
            "forgotten one. The identifier is the username or the email address."
        ),
    },
    "email_code": {
        "tag": "Auth - Email Code",
        "description": (
            "Sign up and sign in with a one-time code emailed to the address. "
            "Start returns a ticket; only the ticket and the code together are a login."
        ),
    },
    "sms_code": {
        "tag": "Auth - SMS Code",
        "description": (
            "Sign up and sign in with a one-time code sent by SMS. The one "
            "identifier that produces an account with no email address at all."
        ),
    },
    "magic_link": {
        "tag": "Auth - Magic Link",
        "description": (
            "Sign up and sign in by following an emailed link. Good exactly "
            "once: the token in the URL is the whole credential."
        ),
    },
}
AUTH_METHOD_ROUTERS = [
    {
        "prefix": f"/auth/{method.replace('_', '-')}",
        "router": f"infrastructure.auth.{method}.rest.router",
        **AUTH_METHOD_TAGS[method],
    }
    for method in AUTH_METHODS
]
if AUTH_SECOND_FACTORS:
    AUTH_METHOD_ROUTERS.append(
        {
            "prefix": "/auth/2fa",
            "router": "infrastructure.auth.twofactor.rest.router",
            "tag": "Auth - Two Factor",
            "description": (
                "Enrol, confirm and use the second factors this deployment "
                "allows. Enrolment is not real until a code confirms it, and a "
                "login with one enrolled finishes at /auth/2fa/verify."
            ),
        }
    )

AUTH_TOKEN_MODES = {"none", "sliding", "session", "rotation"}
AUTH_DEFAULT_TOKEN_MODE = "rotation"
_requested_token_mode = os.getenv("DJANGO_AUTH_TOKEN_MODE", "").lower()
if _requested_token_mode:
    AUTH_TOKEN_MODE = _requested_token_mode
elif OAUTH_MODE in {"sliding", "session", "rotation"}:
    AUTH_TOKEN_MODE = OAUTH_MODE
elif OAUTH_MODE == "all" or AUTH_METHODS or AUTH_SECOND_FACTORS or OAUTH_PROVIDERS:
    # Something here signs people in, so they need a credential an API client can
    # actually carry. Falling through to `none` would hand out a session cookie
    # and an empty access token, which is a working login and an unusable API.
    AUTH_TOKEN_MODE = AUTH_DEFAULT_TOKEN_MODE
else:
    AUTH_TOKEN_MODE = "none"
if AUTH_TOKEN_MODE not in AUTH_TOKEN_MODES:
    raise ImproperlyConfigured(
        "DJANGO_AUTH_TOKEN_MODE must be one of: none, sliding, session, rotation"
    )
# The active mode owns the credential tables, so its app has to be installed --
# whether it was named through DJANGO_OAUTH_MODE or arrived at by the default
# above. Without this, enabling only a login method would issue tokens into a
# table that does not exist.
if AUTH_TOKEN_MODE != "none":
    if OAUTH_CORE_APP not in OAUTH_INSTALLED_APPS:
        OAUTH_INSTALLED_APPS.insert(0, OAUTH_CORE_APP)
    for _token_app in OAUTH_MODE_APPS[AUTH_TOKEN_MODE]:
        if _token_app not in OAUTH_INSTALLED_APPS:
            OAUTH_INSTALLED_APPS.append(_token_app)
# Refresh, revoke and session management for whichever mode is active. Always at
# the same prefix, so a client does not have to know which mode it is talking to.
AUTH_TOKEN_ROUTERS = (
    []
    if AUTH_TOKEN_MODE == "none"
    else [
        {
            "prefix": "/auth/token",
            "router": f"infrastructure.oauth.{AUTH_TOKEN_MODE}.rest.router",
            # Named for the prefix rather than for the mode behind it, because a
            # client reads the same group whichever mode is active -- which is
            # the whole point of publishing them at one prefix.
            "tag": "Auth - Token",
            "description": (
                "Refresh, revoke and list credentials, and trade a browser "
                f"session for one. Answered here by the {AUTH_TOKEN_MODE} mode."
            ),
        }
    ]
)
# Whether an admin session may be traded for a bearer token, which is what lets
# the Swagger page authorise itself for somebody already signed into the admin.
# Staff-only wherever it is on; turning it off unpublishes the route entirely, so
# nothing advertises a bridge this deployment does not want.
AUTH_SESSION_TOKEN_FOR_STAFF = (
    os.getenv("DJANGO_AUTH_SESSION_TOKEN_FOR_STAFF", "true").lower() == "true"
)

AUTH_REDIS_URL = os.getenv("DJANGO_AUTH_REDIS_URL", "redis://127.0.0.1:6379/0")
AUTH_CHALLENGE_STORE = os.getenv(
    "DJANGO_AUTH_CHALLENGE_STORE",
    "infrastructure.auth.core.challenges.RedisChallengeStore",
)
AUTH_CHALLENGE_TTL_SECONDS = int(os.getenv("DJANGO_AUTH_CHALLENGE_TTL_SECONDS", "300"))
AUTH_CHALLENGE_MAX_ATTEMPTS = int(os.getenv("DJANGO_AUTH_CHALLENGE_MAX_ATTEMPTS", "5"))
AUTH_PENDING_LOGIN_TTL_SECONDS = int(os.getenv("DJANGO_AUTH_PENDING_LOGIN_TTL_SECONDS", "600"))
AUTH_CODE_DIGITS = int(os.getenv("DJANGO_AUTH_CODE_DIGITS", "6"))
AUTH_RESEND_COOLDOWN_SECONDS = int(os.getenv("DJANGO_AUTH_RESEND_COOLDOWN_SECONDS", "30"))
AUTH_MAX_SENDS_PER_HOUR = int(os.getenv("DJANGO_AUTH_MAX_SENDS_PER_HOUR", "10"))
AUTH_ACCESS_TOKEN_TTL_SECONDS = int(os.getenv("DJANGO_AUTH_ACCESS_TOKEN_TTL_SECONDS", "3600"))
AUTH_REFRESH_TOKEN_TTL_SECONDS = int(os.getenv("DJANGO_AUTH_REFRESH_TOKEN_TTL_SECONDS", "1209600"))
AUTH_SLIDING_IDLE_TIMEOUT_SECONDS = int(
    os.getenv("DJANGO_AUTH_SLIDING_IDLE_TIMEOUT_SECONDS", "900")
)
AUTH_SMS_BACKEND = os.getenv(
    "DJANGO_AUTH_SMS_BACKEND", "infrastructure.auth.core.delivery.ConsoleSmsBackend"
)
AUTH_EMAIL_BACKEND = os.getenv(
    "DJANGO_AUTH_EMAIL_BACKEND", "infrastructure.auth.core.delivery.DjangoEmailBackend"
)
AUTH_EMAIL_FROM = os.getenv("DJANGO_AUTH_EMAIL_FROM", "no-reply@example.com")
AUTH_SMS_FROM = os.getenv("DJANGO_AUTH_SMS_FROM", "")
AUTH_MAGIC_LINK_BASE_URL = os.getenv("DJANGO_AUTH_MAGIC_LINK_BASE_URL", "")
AUTH_PASSWORD_RESET_BASE_URL = os.getenv("DJANGO_AUTH_PASSWORD_RESET_BASE_URL", "")
AUTH_AUTO_CREATE_USERS = os.getenv("DJANGO_AUTH_AUTO_CREATE_USERS", "true").lower() == "true"
AUTH_TOTP_ISSUER = os.getenv("DJANGO_AUTH_TOTP_ISSUER", "Django Ninja Starter")
AUTH_RECOVERY_CODE_COUNT = int(os.getenv("DJANGO_AUTH_RECOVERY_CODE_COUNT", "10"))

# Signed credentials. HS256 needs only DJANGO_SECRET_KEY to work out of the box;
# an RS*/ES* algorithm needs a real key pair, which the system checks insist on
# rather than silently falling back to something weaker.
AUTH_JWT_ALGORITHM = os.getenv("DJANGO_AUTH_JWT_ALGORITHM", "HS256").upper()
AUTH_JWT_SIGNING_KEY = os.getenv("DJANGO_AUTH_JWT_SIGNING_KEY", "")
AUTH_JWT_VERIFYING_KEY = os.getenv("DJANGO_AUTH_JWT_VERIFYING_KEY", "")
AUTH_JWT_ISSUER = os.getenv("DJANGO_AUTH_JWT_ISSUER", "django-ninja-starter")
AUTH_JWT_AUDIENCE = os.getenv("DJANGO_AUTH_JWT_AUDIENCE", "")
AUTH_JWT_LEEWAY_SECONDS = int(os.getenv("DJANGO_AUTH_JWT_LEEWAY_SECONDS", "30"))

# -- which transports a feature app publishes --------------------------------
#
# Enabling an app installs its tables and, by default, every transport it knows
# how to speak. That default is right for development and wasteful for a
# deployment that only ever calls one of them: a project whose clients speak
# REST pays for the GraphQL schema and the gRPC service registry of every app it
# turned on, in import time at boot and in surface area for the rest of the
# deployment's life.
#
# So each app also takes a list. `DJANGO_SUPPORT_TRANSPORTS=rest,ws` serves the
# support desk's endpoints and its socket and publishes neither its GraphQL
# fields nor its gRPC services. Unset means all of them, which is what keeps
# this invisible to anybody who does not want it.
#
# A list rather than a boolean per transport because the alternative is four
# environment variables per app, and because adding a transport later should not
# mean inventing a variable for every app that speaks it.
TRANSPORTS = ("rest", "graph", "grpc", "ws")


def app_transports(app: str, published: tuple[str, ...]) -> tuple[str, ...]:
    """Which of one app's transports this deployment serves.

    Unset serves everything the app publishes. A name the app does not publish
    is refused rather than ignored: asking for `ws` from the CMS means somebody
    believes the CMS has a socket, and a deployment that quietly served three of
    the four transports they listed would leave them to find out from a client.
    """
    raw = os.getenv(f"DJANGO_{app.upper()}_TRANSPORTS", "").strip()
    if not raw:
        return published
    chosen = tuple(dict.fromkeys(part.strip().lower() for part in raw.split(",") if part.strip()))
    unknown = [name for name in chosen if name not in TRANSPORTS]
    if unknown:
        raise ImproperlyConfigured(
            f"Unknown DJANGO_{app.upper()}_TRANSPORTS: {', '.join(sorted(unknown))}. "
            f"One or more of: {', '.join(TRANSPORTS)}."
        )
    unpublished = [name for name in chosen if name not in published]
    if unpublished:
        raise ImproperlyConfigured(
            f"DJANGO_{app.upper()}_TRANSPORTS names {', '.join(sorted(unpublished))}, "
            f"which `apps.{app}` does not publish. It speaks: {', '.join(published)}."
        )
    return chosen


# The content app. Optional in the same way every login method is: naming it is
# what installs it, and a project that does not name it carries no CMS tables,
# publishes no CMS routes and never imports the package.
CMS_ENABLED = os.getenv("DJANGO_CMS_ENABLED", "false").lower() == "true"
CMS_APP = "apps.cms.apps.CmsConfig"
CMS_INSTALLED_APPS = [CMS_APP] if CMS_ENABLED else []
CMS_TRANSPORTS = app_transports("cms", ("rest", "graph", "grpc")) if CMS_ENABLED else ()
CMS_ROUTERS = (
    [
        {
            "prefix": "/cms",
            "router": "apps.cms.rest.router",
            "tag": "CMS",
            "description": (
                "Read the site an editor built: published pages, their sections "
                "and typed fields, menus, and the site metadata. Public, and "
                "translated per field with a fallback."
            ),
        }
    ]
    if "rest" in CMS_TRANSPORTS
    else []
)
# The languages content may be written in. Deliberately not Django's LANGUAGES,
# which lists every language it ships a name for: "the languages this content is
# written in" has to mean the handful an editor is really expected to fill in.
# Left empty, the app falls back to LANGUAGE_CODE on its own.
CMS_LANGUAGES = [
    code.strip().lower()
    for code in os.getenv("DJANGO_CMS_LANGUAGES", "").split(",")
    if code.strip()
]
CMS_PREVIEW_TTL_SECONDS = int(os.getenv("DJANGO_CMS_PREVIEW_TTL_SECONDS", str(60 * 60 * 24)))
# Where a file an editor uploads on the content screen is written, inside
# whatever `STORAGES["default"]` is. A prefix rather than a path, because the
# storage decides what a path means: a folder under MEDIA_ROOT locally, a key
# prefix in a bucket in production, and the CMS is not entitled to an opinion
# about which.
CMS_UPLOAD_PATH = os.getenv("DJANGO_CMS_UPLOAD_PATH", "cms/uploads")
# The largest file the content screen accepts, in megabytes. Zero means no limit
# -- for a deployment whose storage or reverse proxy already imposes one and
# would rather have a single answer to "how big may this be" than two.
CMS_MAX_UPLOAD_MB = int(os.getenv("DJANGO_CMS_MAX_UPLOAD_MB", "20"))
CMS_MAX_UPLOAD_BYTES = CMS_MAX_UPLOAD_MB * 1024 * 1024

# The notification app. Optional the same way the CMS is: naming it installs its
# tables, its routes and its socket, and a project that does not name it never
# imports the package.
NOTIFICATIONS_ENABLED = os.getenv("DJANGO_NOTIFICATIONS_ENABLED", "false").lower() == "true"
NOTIFICATIONS_APP = "apps.notifications.apps.NotificationsConfig"
NOTIFICATIONS_INSTALLED_APPS = [NOTIFICATIONS_APP] if NOTIFICATIONS_ENABLED else []
NOTIFICATIONS_TRANSPORTS = (
    app_transports("notifications", ("rest", "graph", "grpc", "ws"))
    if NOTIFICATIONS_ENABLED
    else ()
)
# Where the WebSocket is mounted. A setting rather than a constant because it is
# the one part of this app a reverse proxy has to be told about, and a proxy is
# usually easier to point at the app than the other way round. Declared above the
# router because the tag below quotes it.
NOTIFICATIONS_WS_PATH = os.getenv("DJANGO_NOTIFICATIONS_WS_PATH", "/ws/notifications")
# The socket, written into the tag rather than into a route. OpenAPI describes
# request/response over HTTP and has no vocabulary for a long-lived duplex
# connection, and Swagger has no transport to open one -- so a path published for
# it would render an operation whose "Try it out" cannot work. This is the half
# that can be told truthfully: the same group heading a reader is already looking
# at, in Markdown, saying what the socket is and what it accepts. AsyncAPI is the
# format that describes the rest.
NOTIFICATIONS_SOCKET_DOCS = f"""

### The live feed: `{NOTIFICATIONS_WS_PATH}`

A WebSocket, so it is not an operation on this page. `runserver` is WSGI and will
not serve it; any ASGI server will.

**It is useful before it is authenticated.** Connect with no credential at all
and you receive what was addressed to everybody. `{{"command": "authenticate",
"token": "..."}}` adds your own channel to the same connection and replays your
unread backlog, so a client opens one socket rather than one per audience. A
credential offered in the handshake -- `?token=`, a `bearer` subprotocol, an
`Authorization` header, a session cookie -- is honoured at connect instead, and
any command may carry the same `token` to sign in before it runs.

Every frame is JSON, with a `command` going up and a `type` coming down. **The
socket does everything the endpoints below do**, so a client holding one open
needs no HTTP client beside it.

Open to anyone: `ping`, `authenticate`, `whoami`, `deauthenticate`. Needing an
account: `list`, `get`, `count`, `unread`, `read`, `unread_one`, `read_many`,
`read_all`, `dismiss`, `restore`, `dismiss_all` -- each answered with a frame of the same
name, plus `ready`, `authenticated`, `deauthenticated`, `notification`, `state`,
`pong` and `error`. **Errors are frames, not closes** -- a mistyped id costs one
message, not the connection -- and their `title` is the same vocabulary the
endpoints below answer with.

The app's own `docs/notifications.md` carries the frame-by-frame reference.
"""
NOTIFICATIONS_ROUTERS = (
    [
        {
            "prefix": "/notifications",
            "router": "apps.notifications.rest.router",
            "tag": "Notifications",
            "description": (
                "The history a client reads when it opens, and the read state it "
                "keeps. Nothing here creates a notification -- the code with "
                "something to say does -- and new ones arrive over the socket."
                + NOTIFICATIONS_SOCKET_DOCS
            ),
        }
    ]
    if "rest" in NOTIFICATIONS_TRANSPORTS
    else []
)
# How a notification created in one process reaches sockets held open by another.
# The default fans out inside a single process only, which is right for
# development and wrong for anything running more than one worker -- the app's
# settings contract says so out loud.
NOTIFICATIONS_BROKER = os.getenv(
    "DJANGO_NOTIFICATIONS_BROKER", "apps.notifications.broadcast.MemoryBroker"
)
NOTIFICATIONS_REDIS_URL = os.getenv("DJANGO_NOTIFICATIONS_REDIS_URL", AUTH_REDIS_URL)
NOTIFICATIONS_CHANNEL_PREFIX = os.getenv("DJANGO_NOTIFICATIONS_CHANNEL_PREFIX", "notifications")
# How many unread notifications a socket is caught up with on connect. The list
# endpoint is where the rest of the history lives; this is only so that a client
# that reconnects does not have to make an HTTP call to find out what it missed.
NOTIFICATIONS_SOCKET_BACKLOG = int(os.getenv("DJANGO_NOTIFICATIONS_SOCKET_BACKLOG", "20"))
# How many commands one socket may send a minute before it is refused; zero
# turns the limit off. Each `list` is two queries and each `authenticate` a
# token lookup, so a loop on one connection would otherwise cost the database.
NOTIFICATIONS_SOCKET_COMMANDS_PER_MINUTE = int(
    os.getenv("DJANGO_NOTIFICATIONS_SOCKET_COMMANDS_PER_MINUTE", "120")
)
# How long a notification is kept. `manage.py notifications_prune` deletes what
# is older, and nothing does so on its own: deleting rows on a timer nobody
# asked for is the kind of surprise a starter should not ship. Zero -- the
# default -- means keep everything, so a project that never schedules the
# command never silently loses history.
NOTIFICATIONS_RETENTION_DAYS = int(os.getenv("DJANGO_NOTIFICATIONS_RETENTION_DAYS", "0"))

# The shop app. Optional the same way the CMS and the notifications are: naming
# it installs its tables, its routes and its admin, and a project that does not
# name it never imports the package.
SHOP_ENABLED = os.getenv("DJANGO_SHOP_ENABLED", "false").lower() == "true"
SHOP_APP = "apps.shop.apps.ShopConfig"
SHOP_INSTALLED_APPS = [SHOP_APP] if SHOP_ENABLED else []
SHOP_TRANSPORTS = app_transports("shop", ("rest", "graph", "grpc")) if SHOP_ENABLED else ()
SHOP_ROUTERS = (
    [
        {
            "prefix": "/shop",
            "router": "apps.shop.rest.router",
            "tag": "Shop",
            "description": (
                "The catalogue a shop keeps: categories and the attributes they "
                "declare, products with their variants and specs, curated "
                "collections, and the discounts running on them. Reading is "
                "public; the basket, the reviews and the likes belong to the "
                "account that called. Nothing here writes to the catalogue -- "
                "that is the admin's job."
            ),
        }
    ]
    if "rest" in SHOP_TRANSPORTS
    else []
)
# The one currency every price is quoted in. A catalogue priced in several needs
# a conversion policy, a rounding policy and a display policy, and inventing
# those silently is worse than saying a shop has one currency.
SHOP_CURRENCY = os.getenv("DJANGO_SHOP_CURRENCY", "USD").upper()
# Whether a review waits for a moderator before anybody else can read it. On by
# default: a storefront that publishes whatever is typed into it is a spam
# target from the first week.
SHOP_REVIEW_MODERATION = os.getenv("DJANGO_SHOP_REVIEW_MODERATION", "true").lower() == "true"
# How an order is paid. Empty means `wallet` wherever the wallet app is
# installed -- orders are paid from the customer's balance, and only that way --
# and `manual` (settled by an operator in the admin) where it is not.
SHOP_PAYMENT_PROVIDER = os.getenv("DJANGO_SHOP_PAYMENT_PROVIDER", "")
SHOP_MAX_ITEM_QUANTITY = int(os.getenv("DJANGO_SHOP_MAX_ITEM_QUANTITY", "99"))
SHOP_PAGE_SIZE = int(os.getenv("DJANGO_SHOP_PAGE_SIZE", "24"))
SHOP_MAX_PAGE_SIZE = int(os.getenv("DJANGO_SHOP_MAX_PAGE_SIZE", "100"))

# The wallet app. Optional the same way the others are, and rather more
# consequential to turn on: naming it installs the tables that hold people's
# money, so a deployment that names it should mean it.
WALLET_ENABLED = os.getenv("DJANGO_WALLET_ENABLED", "false").lower() == "true"
WALLET_APP = "apps.wallet.apps.WalletConfig"
WALLET_INSTALLED_APPS = [WALLET_APP] if WALLET_ENABLED else []
WALLET_TRANSPORTS = app_transports("wallet", ("rest", "graph", "grpc")) if WALLET_ENABLED else ()
WALLET_ROUTERS = (
    [
        {
            "prefix": "/wallet",
            "router": "apps.wallet.rest.router",
            "tag": "Wallet",
            "description": (
                "One wallet per account: what is in it, what is on its way, and "
                "every movement it has ever had. The balance is derived from the "
                "entries rather than stored, so it is always two numbers -- what "
                "is settled and what is merely pending -- and never one. The ways "
                "to pay are configured by an administrator rather than compiled "
                "in, so `/wallet/methods` is the only place a client can learn "
                "what this deployment takes, what it charges and what it "
                "converts at. Nothing here is scoped by a parameter: every call "
                "resolves the wallet from the account that made it."
            ),
        }
    ]
    if "rest" in WALLET_TRANSPORTS
    else []
)
# The currency every wallet is denominated in. Amounts are stored as bare
# decimals, so this is the only record of what they mean -- changing it on a
# deployment that already holds money redenominates every balance in it.
WALLET_CURRENCY = os.getenv("DJANGO_WALLET_CURRENCY", "USD").upper()
# Which rails this deployment has actually integrated. The outer gate: an
# administrator can configure a payment method in the admin, but if its rail is
# not named here it is never published. Empty means every rail the app knows.
WALLET_METHODS = tuple(
    rail.strip().lower()
    for rail in os.getenv("DJANGO_WALLET_METHODS", "").split(",")
    if rail.strip()
)
# Whether an account's first wallet request opens one for it. On by default,
# because "every account has a wallet" is the promise the app makes, and a
# project that has to remember to open one will forget for exactly one user.
WALLET_AUTO_CREATE = os.getenv("DJANGO_WALLET_AUTO_CREATE", "true").lower() == "true"
# The secret a payment rail signs its confirmations with, one per method:
#
#   DJANGO_WALLET_WEBHOOK_SECRETS=stripe-card:whsec_abc,coinbase:xyz
#
# Per method rather than per deployment because the secrets belong to different
# companies, and a processor that leaks one should not be able to confirm
# movements on another's rail. In the environment rather than in a column
# because a secret in the database is a secret in every backup and on an admin
# screen. A method named here is a method whose webhook this deployment can
# verify; a method not named confirms nothing, which is the safe direction to
# fail -- movements stay pending and somebody notices the queue.
WALLET_WEBHOOK_SECRETS = {
    pair.split(":", 1)[0].strip(): pair.split(":", 1)[1].strip()
    for pair in os.getenv("DJANGO_WALLET_WEBHOOK_SECRETS", "").split(",")
    if ":" in pair
}
# How far out of date a signed confirmation may be, in seconds. The signature
# covers the timestamp, so this is what stops a confirmation captured off the
# wire from being replayed tomorrow.
WALLET_WEBHOOK_TOLERANCE_SECONDS = int(os.getenv("DJANGO_WALLET_WEBHOOK_TOLERANCE_SECONDS", "300"))
# Hosted payment gateways a wallet can be topped up through, configured the way
# sign-in providers are: fill a gateway's keys and it is offered, leave them
# empty and it does not exist. Each is reached through a payment method (in the
# admin) whose code is the gateway's key. See `apps.wallet.gateways`.
_GATEWAY_SANDBOX = os.getenv("DJANGO_WALLET_GATEWAY_SANDBOX", "false").lower() == "true"
WALLET_GATEWAYS = {
    "zarinpal": {"merchant_id": os.getenv("ZARINPAL_MERCHANT_ID", "")},
    "idpay": {"api_key": os.getenv("IDPAY_API_KEY", "")},
    "zibal": {"merchant": os.getenv("ZIBAL_MERCHANT", "")},
    "nextpay": {"api_key": os.getenv("NEXTPAY_API_KEY", "")},
    "payir": {"api_key": os.getenv("PAYIR_API_KEY", "")},
    "vandar": {"api_key": os.getenv("VANDAR_API_KEY", "")},
    "saman": {"terminal_id": os.getenv("SAMAN_TERMINAL_ID", "")},
    "mellat": {
        "terminal_id": os.getenv("MELLAT_TERMINAL_ID", ""),
        "username": os.getenv("MELLAT_USERNAME", ""),
        "password": os.getenv("MELLAT_PASSWORD", ""),
    },
    "sadad": {
        "merchant_id": os.getenv("SADAD_MERCHANT_ID", ""),
        "terminal_id": os.getenv("SADAD_TERMINAL_ID", ""),
        "terminal_key": os.getenv("SADAD_TERMINAL_KEY", ""),
    },
    "stripe": {"secret_key": os.getenv("STRIPE_SECRET_KEY", "")},
    "paypal": {
        "client_id": os.getenv("PAYPAL_CLIENT_ID", ""),
        "client_secret": os.getenv("PAYPAL_CLIENT_SECRET", ""),
    },
}
# Sandbox applies to the gateways that have one. Zibal and Pay.ir need no
# credentials in sandbox, so turning this on offers them straight away.
for _gateway in WALLET_GATEWAYS.values():
    _gateway["sandbox"] = _GATEWAY_SANDBOX  # type: ignore[assignment]
# This wallet's public URL prefix, e.g. https://api.example.com/api/wallet. The
# gateways send customers back under it; empty derives it from the request.
WALLET_GATEWAY_CALLBACK_URL = os.getenv("DJANGO_WALLET_GATEWAY_CALLBACK_URL", "")
# The front-end page a customer lands on afterwards, given ?entry=&status=.
# Empty answers the return trip with the entry as JSON.
WALLET_GATEWAY_RETURN_URL = os.getenv("DJANGO_WALLET_GATEWAY_RETURN_URL", "")
WALLET_GATEWAY_TIMEOUT_SECONDS = int(os.getenv("DJANGO_WALLET_GATEWAY_TIMEOUT_SECONDS", "15"))
# Reading a balance costs one checkpoint row plus every entry written since it,
# so the archive keeps that second number small. Either trigger is enough: an
# entry old enough, or enough of them to slow a read down.
WALLET_ARCHIVE_AFTER_DAYS = int(os.getenv("DJANGO_WALLET_ARCHIVE_AFTER_DAYS", "1"))
WALLET_ARCHIVE_THRESHOLD = int(os.getenv("DJANGO_WALLET_ARCHIVE_THRESHOLD", "20"))
# How long a movement may wait on its rail before `manage.py wallet_expire` gives
# up on it, in hours. Zero -- the default -- means never, because the right
# window depends on the slowest rail a deployment runs: a card authorisation is
# stale in a day, a bank transfer is not late until the third. Requests waiting
# on an operator are never expired by the job; that wait is a person's.
WALLET_EXPIRE_AFTER_HOURS = int(os.getenv("DJANGO_WALLET_EXPIRE_AFTER_HOURS", "0"))
# How far below zero a wallet may go. Zero -- the default -- means never, which
# is the only safe default: anything else is credit being extended, and this app
# does not collect it.
WALLET_OVERDRAFT_LIMIT = Decimal(os.getenv("DJANGO_WALLET_OVERDRAFT_LIMIT", "0"))
# The deployment's own bounds, in the wallet currency, checked on top of whatever
# each configured method allows. Zero means no bound. The withdrawal ceiling is
# the cheapest defence there is against a compromised account emptying a wallet
# in a single call.
WALLET_MIN_DEPOSIT = Decimal(os.getenv("DJANGO_WALLET_MIN_DEPOSIT", "0"))
WALLET_MAX_DEPOSIT = Decimal(os.getenv("DJANGO_WALLET_MAX_DEPOSIT", "0"))
WALLET_MIN_WITHDRAWAL = Decimal(os.getenv("DJANGO_WALLET_MIN_WITHDRAWAL", "0"))
WALLET_MAX_WITHDRAWAL = Decimal(os.getenv("DJANGO_WALLET_MAX_WITHDRAWAL", "0"))
WALLET_PAGE_SIZE = int(os.getenv("DJANGO_WALLET_PAGE_SIZE", "50"))
WALLET_MAX_PAGE_SIZE = int(os.getenv("DJANGO_WALLET_MAX_PAGE_SIZE", "200"))

# How much client-supplied `metadata` one movement may carry, in bytes. This is a
# field the caller fills in, on every deposit, withdrawal and transfer, and it is
# returned on every read of that entry -- so uncapped it is a way for an
# authenticated account to make the ledger expensive for everybody, a movement at
# a time. Generous for what the field is for: an order id, a note, a few tags.
# Zero means no cap, for a deployment that has its own limit in front.
WALLET_MAX_METADATA_BYTES = int(os.getenv("DJANGO_WALLET_MAX_METADATA_BYTES", "4096"))

# The club app. Optional the same way the others are: naming it installs its
# tables, its routes and its admin, and a project that does not name it never
# imports the package. It is the one app here designed to be told about what the
# *others* do -- see `apps.club.events` -- so it is useful on its own and more
# useful beside a shop or a wallet.
CLUB_ENABLED = os.getenv("DJANGO_CLUB_ENABLED", "false").lower() == "true"
CLUB_APP = "apps.club.apps.ClubConfig"
CLUB_INSTALLED_APPS = [CLUB_APP] if CLUB_ENABLED else []
CLUB_TRANSPORTS = app_transports("club", ("rest", "graph", "grpc")) if CLUB_ENABLED else ()
CLUB_ROUTERS = (
    [
        {
            "prefix": "/club",
            "router": "apps.club.rest.router",
            "tag": "Club",
            "description": (
                "Clubs with a levelled ladder, and missions that complete "
                "themselves. An account belongs to one club at a time, earns XP "
                "for things it does elsewhere in the deployment, and climbs a "
                "ladder the club defines. Nothing here claims a mission: the "
                "engine is told by the app where the thing actually happened, so "
                "`/club/events` is the honest list of what this deployment can "
                "build a mission out of."
            ),
        }
    ]
    if "rest" in CLUB_TRANSPORTS
    else []
)
# Dotted module paths that register your own app's events. Importing one is what
# puts its events in the registry, which is how a mission can be built out of
# code this starter has never seen.
CLUB_EVENT_SOURCES = [
    path.strip() for path in os.getenv("DJANGO_CLUB_EVENT_SOURCES", "").split(",") if path.strip()
]
# The slug of a club every new account is put in as it is created. Empty puts
# nobody anywhere, and then a mission on `accounts.user.registered` never pays:
# an account is in no club at the moment it exists.
CLUB_JOIN_ON_SIGNUP = os.getenv("DJANGO_CLUB_JOIN_ON_SIGNUP", "").strip()
CLUB_PAGE_SIZE = int(os.getenv("DJANGO_CLUB_PAGE_SIZE", "50"))
CLUB_MAX_PAGE_SIZE = int(os.getenv("DJANGO_CLUB_MAX_PAGE_SIZE", "200"))

# The feature flags app. Optional the same way the others are: naming it
# installs its two tables, its routes and its admin. `apps.flags.is_enabled`
# answers False in a project that does not name it, so other apps may call it.
FLAGS_ENABLED = os.getenv("DJANGO_FLAGS_ENABLED", "false").lower() == "true"
FLAGS_APP = "apps.flags.apps.FlagsConfig"
FLAGS_INSTALLED_APPS = [FLAGS_APP] if FLAGS_ENABLED else []
FLAGS_TRANSPORTS = app_transports("flags", ("rest", "graph", "grpc")) if FLAGS_ENABLED else ()
FLAGS_ROUTERS = (
    [
        {
            "prefix": "/flags",
            "router": "apps.flags.rest.router",
            "tag": "Feature flags",
            "description": (
                "Feature flags: a global switch, per-account overrides and a "
                "percentage rollout. `/flags/me` is every flag evaluated for the "
                "caller; everything else is for staff."
            ),
        }
    ]
    if "rest" in FLAGS_TRANSPORTS
    else []
)

# Scoped API keys for scripts and services. Optional like every feature app.
# A key opens only the endpoints that ask for `apps.apikeys.auth.ApiKeyAuth`,
# and can only be given scopes named here, so none can be made while it is empty.
APIKEYS_ENABLED = os.getenv("DJANGO_APIKEYS_ENABLED", "false").lower() == "true"
APIKEYS_APP = "apps.apikeys.apps.ApiKeysConfig"
APIKEYS_INSTALLED_APPS = [APIKEYS_APP] if APIKEYS_ENABLED else []
APIKEYS_TRANSPORTS = app_transports("apikeys", ("rest", "graph", "grpc")) if APIKEYS_ENABLED else ()
APIKEYS_ROUTERS = (
    [
        {
            "prefix": "/api-keys",
            "router": "apps.apikeys.rest.router",
            "tag": "API keys",
            "description": (
                "Create and revoke scoped, expiring keys. A key is shown once and is "
                "sent as `X-API-Key` to the endpoints that accept one."
            ),
        }
    ]
    if "rest" in APIKEYS_TRANSPORTS
    else []
)
API_KEY_SCOPES = [
    scope.strip() for scope in os.getenv("DJANGO_API_KEY_SCOPES", "").split(",") if scope.strip()
]

# The support app. Optional the same way the CMS, the notifications and the shop
# are: naming it installs its tables, its routes, its admin and its socket, and
# a project that does not name it never imports the package.
SUPPORT_ENABLED = os.getenv("DJANGO_SUPPORT_ENABLED", "false").lower() == "true"
SUPPORT_APP = "apps.support.apps.SupportConfig"
SUPPORT_INSTALLED_APPS = [SUPPORT_APP] if SUPPORT_ENABLED else []
SUPPORT_TRANSPORTS = (
    app_transports("support", ("rest", "graph", "grpc", "ws")) if SUPPORT_ENABLED else ()
)
# Where the WebSocket is mounted. A setting rather than a constant because it is
# the one part of this app a reverse proxy has to be told about, and a proxy is
# usually easier to point at the app than the other way round. Declared above
# the router because the tag below quotes it.
SUPPORT_WS_PATH = os.getenv("DJANGO_SUPPORT_WS_PATH", "/ws/support")
# The letters in front of a ticket reference -- `SUP-3F7A2B`. Branding, so it is
# a setting; the digits after it are random rather than sequential, because a
# sequence publishes how many tickets the desk has ever had to anybody who opens
# one.
SUPPORT_REFERENCE_PREFIX = os.getenv("DJANGO_SUPPORT_REFERENCE_PREFIX", "SUP")
# The socket, written into the tag rather than into a route. OpenAPI describes
# request/response over HTTP and has no vocabulary for a long-lived duplex
# connection, and Swagger has no transport to open one -- so a path published for
# it would render an operation whose "Try it out" cannot work. This is the half
# that can be told truthfully, in the same group heading a reader is already
# looking at. AsyncAPI is the format that describes the rest.
SUPPORT_SOCKET_DOCS = f"""

### The live conversation: `{SUPPORT_WS_PATH}`

A WebSocket, so it is not an operation on this page. `runserver` is WSGI and will
not serve it; any ASGI server will.

**Unlike the notification socket, this one is useless until it is
authenticated** -- there is no public support traffic, and a channel anybody
could join would be a channel anybody could read. The handshake is still
accepted without a credential, so a page can open the socket while its token is
still being fetched. `{{"command": "authenticate", "token": "..."}}` then
subscribes the connection to that account's own channel, the desk channel if it
is staff, and the threads it is currently in -- so one socket carries every
conversation somebody is part of. A credential offered in the handshake --
`?token=`, a `bearer` subprotocol, an `Authorization` header, a session cookie
-- is honoured at connect instead, and any command may carry the same `token` to
sign in before it runs.

Every frame is JSON, with a `command` going up and a `type` coming down. **The
socket does everything the endpoints below do**, with one exception that is a
protocol limit rather than a choice: a file has to be uploaded over
`POST /support/uploads`, because a WebSocket frame cannot carry a multipart
body. The message that carries it is then sent over the socket like any other.

Open to anyone: `ping`, `authenticate`, `whoami`, `deauthenticate`. Reading:
`tickets`, `ticket`, `messages`, `unread`, `categories`, `subscribe`,
`unsubscribe`. Talking: `open`, `send`, `note`, `edit`, `delete`, `read`,
`unread_ticket`, `typing`, `presence`. Either side: `status`, `close`, `reopen`,
`rate`. The desk's own: `assign`, `claim`, `priority`, `tag`, `invite`, `tags`,
`canned`, `stats`.

Frames coming down: `ready`, `authenticated`, `deauthenticated`, `whoami`,
`pong`, `message`, `ticket`, `typing`, `presence`, `read`, `error`, and one
named for each command that answers. **Errors are frames, not closes** -- a
mistyped id costs one message, not the conversation -- and their `title` is the
same vocabulary the endpoints below answer with.

The app's own `docs/support.md` carries the frame-by-frame reference.
"""
SUPPORT_ROUTERS = (
    [
        {
            "prefix": "/support",
            "router": "apps.support.rest.router",
            "tag": "Support",
            "description": (
                "Tickets and live chat between a client and the desk. A client "
                "sees the conversations they opened; a member of staff sees the "
                "queue, the internal notes, the assignment and the numbers. The "
                "same account, the same endpoints, two different answers." + SUPPORT_SOCKET_DOCS
            ),
        }
    ]
    if "rest" in SUPPORT_TRANSPORTS
    else []
)
# How a message posted in one process reaches sockets held open by another. The
# default fans out inside a single process only, which is right for development
# and wrong for anything running more than one worker -- for a chat app that is
# not a degraded experience but a broken one, and the app's settings contract
# says so out loud.
SUPPORT_BROKER = os.getenv("DJANGO_SUPPORT_BROKER", "apps.support.broadcast.MemoryBroker")
SUPPORT_REDIS_URL = os.getenv("DJANGO_SUPPORT_REDIS_URL", AUTH_REDIS_URL)
SUPPORT_CHANNEL_PREFIX = os.getenv("DJANGO_SUPPORT_CHANNEL_PREFIX", "support")
# How many recent messages a client is handed when it joins a thread, so that
# opening a conversation renders immediately rather than after a round trip. The
# messages endpoint is where the rest of the history lives.
SUPPORT_SOCKET_BACKLOG = int(os.getenv("DJANGO_SUPPORT_SOCKET_BACKLOG", "30"))
# How long a closed ticket is kept. `manage.py support_prune` deletes what is
# older, and nothing does so on its own: deleting a customer's support history
# on a timer nobody asked for is the kind of surprise a starter must not ship.
# Zero -- the default -- means keep everything, so a project that never
# schedules the command never silently loses a complaint.
SUPPORT_RETENTION_DAYS = int(os.getenv("DJANGO_SUPPORT_RETENTION_DAYS", "0"))
# Where a file attached to a message is written, inside whatever
# `STORAGES["default"]` is. A prefix rather than a path, because the storage
# decides what a path means: a folder under MEDIA_ROOT locally, a key prefix in
# a bucket in production.
SUPPORT_UPLOAD_PATH = os.getenv("DJANGO_SUPPORT_UPLOAD_PATH", "support/uploads")
# The largest file anybody may attach, in megabytes. Zero means no limit -- for
# a deployment whose storage or reverse proxy already imposes one and would
# rather have a single answer to "how big may this be" than two.
SUPPORT_MAX_UPLOAD_MB = int(os.getenv("DJANGO_SUPPORT_MAX_UPLOAD_MB", "10"))
SUPPORT_MAX_UPLOAD_BYTES = SUPPORT_MAX_UPLOAD_MB * 1024 * 1024
# What the desk accepts, as extensions. An allowlist, because a support desk is
# a place strangers send you files -- the worst possible place to be relaxed
# about it. Left empty, the app applies no extension check at all, which is a
# choice a deployment is allowed to make out loud.
# Written with or without the leading dot, because both are what somebody
# reaches for and the app compares against `.png`. `png,jpg` used to be accepted
# and then match nothing, which turns a desk that quietly rejects every
# attachment into the deployment's problem to diagnose.
SUPPORT_UPLOAD_EXTENSIONS = [
    f".{extension.strip().lower().lstrip('.')}"
    for extension in os.getenv("DJANGO_SUPPORT_UPLOAD_EXTENSIONS", "").split(",")
    if extension.strip().strip(".")
] or None

# The files app. Optional the same way the others are: naming it installs its
# table, its routes and its admin. Files go through `STORAGES["default"]`, so
# pointing that at S3 (below) moves them without this app knowing.
FILES_ENABLED = os.getenv("DJANGO_FILES_ENABLED", "false").lower() == "true"
FILES_APP = "apps.files.apps.FilesConfig"
FILES_INSTALLED_APPS = [FILES_APP] if FILES_ENABLED else []
FILES_TRANSPORTS = app_transports("files", ("rest", "graph", "grpc")) if FILES_ENABLED else ()
FILES_ROUTERS = (
    [
        {
            "prefix": "/files",
            "router": "apps.files.rest.router",
            "tag": "Files",
            "description": (
                "Files an account uploads and owns. The content is sniffed rather "
                "than trusted, stored under a random name, and only its owner or "
                "staff may list, download or delete it."
            ),
        }
    ]
    if "rest" in FILES_TRANSPORTS
    else []
)
FILES_UPLOAD_PATH = os.getenv("DJANGO_FILES_UPLOAD_PATH", "files")
# Zero means no limit, for a deployment whose proxy already imposes one.
FILES_MAX_UPLOAD_MB = int(os.getenv("DJANGO_FILES_MAX_UPLOAD_MB", "10"))
FILES_MAX_UPLOAD_BYTES = FILES_MAX_UPLOAD_MB * 1024 * 1024
#: How much one account may have stored in total; 0 means no quota.
FILES_QUOTA_MB = int(os.getenv("DJANGO_FILES_QUOTA_MB", "0"))

OAUTH_ENCRYPTION_KEY = os.getenv("DJANGO_OAUTH_ENCRYPTION_KEY", "")
OAUTH_STATE_TTL_SECONDS = int(os.getenv("DJANGO_OAUTH_STATE_TTL_SECONDS", "600"))
OAUTH_HTTP_TIMEOUT_SECONDS = float(os.getenv("DJANGO_OAUTH_HTTP_TIMEOUT_SECONDS", "10"))
OAUTH_CLOCK_SKEW_SECONDS = int(os.getenv("DJANGO_OAUTH_CLOCK_SKEW_SECONDS", "60"))
OAUTH_LOGIN_REDIRECT_URL = os.getenv("DJANGO_OAUTH_LOGIN_REDIRECT_URL", "/")
OAUTH_AUTO_CREATE_USERS = os.getenv("DJANGO_OAUTH_AUTO_CREATE_USERS", "true").lower() == "true"
OAUTH_STORE_PROVIDER_TOKENS = (
    os.getenv("DJANGO_OAUTH_STORE_PROVIDER_TOKENS", "false").lower() == "true"
)
OAUTH_USER_RESOLVER = os.getenv("DJANGO_OAUTH_USER_RESOLVER", "")

# The two transports that sit beside REST. Every app that publishes an API
# publishes all three off one service class, so these switches decide which
# *doors* are open, never what is behind them: turning either off unpublishes an
# endpoint and changes no behaviour.
# What each installed feature app is allowed to publish, keyed by the module name
# `AppConfig.name` carries. `config/graph.py` and `config/grpc.py` discover their
# contributions by walking the installed apps, so this is how they learn that an
# app was installed to serve REST only. An app absent from this mapping -- every
# infrastructure app -- publishes whatever it has, because the transports there
# are the project's own and are turned off by the global flags below.
# Outgoing webhooks. Optional like every feature app: naming it installs its
# tables and routes. Deliveries are sent by `manage.py webhooks_deliver`, which
# a scheduler runs; nothing is sent from inside a request.
WEBHOOKS_ENABLED = os.getenv("DJANGO_WEBHOOKS_ENABLED", "false").lower() == "true"
WEBHOOKS_APP = "apps.webhooks.apps.WebhooksConfig"
WEBHOOKS_INSTALLED_APPS = [WEBHOOKS_APP] if WEBHOOKS_ENABLED else []
WEBHOOKS_TRANSPORTS = (
    app_transports("webhooks", ("rest", "graph", "grpc")) if WEBHOOKS_ENABLED else ()
)
WEBHOOKS_ROUTERS = (
    [
        {
            "prefix": "/webhooks",
            "router": "apps.webhooks.rest.router",
            "tag": "Webhooks",
            "description": (
                "Register https endpoints to be told about this account's events. "
                "Every delivery is signed with HMAC-SHA256 in `X-Webhook-Signature`, "
                "retried with exponential backoff, and every attempt is recorded."
            ),
        }
    ]
    if "rest" in WEBHOOKS_TRANSPORTS
    else []
)
WEBHOOKS_MAX_ATTEMPTS = int(os.getenv("DJANGO_WEBHOOKS_MAX_ATTEMPTS", "6"))
WEBHOOKS_BACKOFF_SECONDS = int(os.getenv("DJANGO_WEBHOOKS_BACKOFF_SECONDS", "30"))
WEBHOOKS_TIMEOUT_SECONDS = int(os.getenv("DJANGO_WEBHOOKS_TIMEOUT_SECONDS", "10"))
# Test pings and redeliveries one account may queue per hour. 0 removes the cap.
WEBHOOKS_MANUAL_SENDS_PER_HOUR = int(os.getenv("DJANGO_WEBHOOKS_MANUAL_SENDS_PER_HOUR", "60"))
#: Consecutive failed tries after which an endpoint is switched off; 0 never does.
WEBHOOKS_DISABLE_AFTER_FAILURES = int(os.getenv("DJANGO_WEBHOOKS_DISABLE_AFTER_FAILURES", "0"))
# Queue the installed apps' own events (`shop.order.paid`, `wallet.entry.settled`, ...).
WEBHOOKS_APP_EVENTS = os.getenv("DJANGO_WEBHOOKS_APP_EVENTS", "false").lower() == "true"

APP_TRANSPORTS = {
    "apps.cms": CMS_TRANSPORTS,
    "apps.notifications": NOTIFICATIONS_TRANSPORTS,
    "apps.shop": SHOP_TRANSPORTS,
    "apps.support": SUPPORT_TRANSPORTS,
    "apps.wallet": WALLET_TRANSPORTS,
    "apps.club": CLUB_TRANSPORTS,
    "apps.webhooks": WEBHOOKS_TRANSPORTS,
    "apps.files": FILES_TRANSPORTS,
    # Always installed, through `api_registry.json`.
    "apps.audit": ("rest", "graph", "grpc"),
    "apps.flags": FLAGS_TRANSPORTS,
    "apps.apikeys": APIKEYS_TRANSPORTS,
}

# How often one caller may ask, whichever endpoint they are asking. A correct
# credential is not a licence to make a hundred thousand requests, and the
# catalogue that authenticates nobody is the endpoint most worth scraping -- so
# there are two default scopes, and which one applies is decided per request:
# `ANON` counts by IP where nothing was proved, `AUTH` counts by credential
# everywhere else. Counting an authenticated caller by IP would make an office
# behind one NAT throttle itself.
#
# `LOGIN` is separate and much tighter, for the endpoints that take a secret and
# say whether it was right. The authentication core already limits guesses
# against one account; this is the axis that cannot see -- fifty thousand
# accounts tried once each, which is the attack people actually run.
#
# `LOGIN` is counted per IP, so the number has to survive an office behind one
# NAT all arriving at nine -- while still being nowhere near what credential
# stuffing needs, which is thousands a minute against a list.
#
# `UPLOAD` is separate because the cost of one of those requests is a disk.
#
# Each is `<count>/<period>`, where period is s, m, h or d. Empty turns that
# scope off, which is the honest way to let a deployment that rate-limits at its
# edge avoid counting everything twice.
#
# The counters live in the default cache, so these are per process until that
# cache is Redis or Memcached. See `infrastructure/common/throttling.py`.
API_THROTTLE_ANON = os.getenv("DJANGO_API_THROTTLE_ANON", "120/min")
API_THROTTLE_AUTH = os.getenv("DJANGO_API_THROTTLE_AUTH", "600/min")
API_THROTTLE_LOGIN = os.getenv("DJANGO_API_THROTTLE_LOGIN", "60/min")
API_THROTTLE_UPLOAD = os.getenv("DJANGO_API_THROTTLE_UPLOAD", "60/hour")
# How many proxies of ours sit in front and append to `X-Forwarded-For`. Unset keeps
# the header as the client sent it, for throttles and for sign-in records; a number
# reads the address that many entries from the right, which a client cannot choose.
_PROXY_COUNT = os.getenv("DJANGO_TRUSTED_PROXY_COUNT", "")
TRUSTED_PROXY_COUNT = int(_PROXY_COUNT) if _PROXY_COUNT else None
# What Django Ninja's own throttles read.
NINJA_NUM_PROXIES = TRUSTED_PROXY_COUNT

GRAPHQL_ENABLED = os.getenv("DJANGO_GRAPHQL_ENABLED", "true").lower() == "true"
# The in-browser query editor. Handy in development, and an unauthenticated
# schema browser in production, so it is off here and turned on by the
# development settings -- which is the only honest way to write it. Deriving the
# default from `DEBUG` reads better and does not work: this module's `DEBUG` is
# always False, and `development.py` raising it does so after this line has
# already run, so the editor would be off in the one place it is wanted.
GRAPHQL_GRAPHIQL = os.getenv("DJANGO_GRAPHQL_GRAPHIQL", "false").lower() == "true"
# What one GraphQL request is allowed to cost. REST bounds a request by its
# route -- an endpoint reads what it reads -- but a GraphQL caller composes the
# query, so the cost of a request is whatever the schema's edges let them nest.
# Every one of these apps' schemas has a cycle in it (a product has a category
# which has products), which is all it takes for a short query to ask for a
# cartesian product of the catalogue.
#
# Three limits rather than one, because there are three ways to spend the
# server's afternoon and each is cheap to check:
#
# * `DEPTH` bounds nesting, which is the recursive-cycle attack.
# * `ALIASES` bounds asking for the *same* expensive field many times under
#   different names, which nesting limits do not see at all.
# * `TOKENS` bounds the document before it is parsed, so an enormous query costs
#   a rejection rather than a parse.
#
# Generous by default -- a real client's deepest legitimate query is nowhere
# near ten levels -- because a limit that breaks honest queries gets raised to
# infinity by the first person it pages at 3am.
GRAPHQL_MAX_DEPTH = int(os.getenv("DJANGO_GRAPHQL_MAX_DEPTH", "10"))
GRAPHQL_MAX_ALIASES = int(os.getenv("DJANGO_GRAPHQL_MAX_ALIASES", "15"))
GRAPHQL_MAX_TOKENS = int(os.getenv("DJANGO_GRAPHQL_MAX_TOKENS", "2000"))
# Whether the schema will describe itself. Introspection is what GraphiQL and
# every code generator read, and it is also how somebody who has just found the
# endpoint learns every type, field and mutation on it in one request. On by
# default because a public API's schema is usually meant to be public and
# turning it off breaks the tooling; a deployment whose API is internal should
# set this false, and `production.py` does not decide for it either way.
GRAPHQL_INTROSPECTION = os.getenv("DJANGO_GRAPHQL_INTROSPECTION", "true").lower() == "true"
# Which hosts a browser may open a WebSocket from. Browsers do not apply the
# same-origin policy to WebSockets -- any page can ask for a socket to any host
# and the browser sends the handshake, with cookies -- and these sockets accept a
# session cookie as identity. Left unset this follows ALLOWED_HOSTS, because the
# pages that legitimately open these sockets are the pages this deployment
# serves. A project whose frontend is on another domain names it here. `*` turns
# the check off.
WEBSOCKET_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("DJANGO_WEBSOCKET_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

GRPC_ENABLED = os.getenv("DJANGO_GRPC_ENABLED", "true").lower() == "true"
GRPC_PORT = int(os.getenv("DJANGO_GRPC_PORT", "50051"))

INSTALLED_APPS = [
    # Unfold themes the admin by overriding its templates, so it has to be found
    # before the app whose templates it replaces. Its contrib apps are the same
    # arrangement for filters, form widgets and nested inlines.
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "unfold.contrib.inlines",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Always installed, and always first among this project's own apps. Every
    # other table here points at AUTH_USER_MODEL, and Django's advice is to own
    # that model from the first migration rather than swap it in later.
    ACCOUNTS_APP,
    *registered_app_configs(BASE_DIR / "src" / "config" / "api_registry.json"),
    *OAUTH_INSTALLED_APPS,
    *AUTH_INSTALLED_APPS,
    *CMS_INSTALLED_APPS,
    *NOTIFICATIONS_INSTALLED_APPS,
    *SHOP_INSTALLED_APPS,
    *SUPPORT_INSTALLED_APPS,
    *WALLET_INSTALLED_APPS,
    *CLUB_INSTALLED_APPS,
    *WEBHOOKS_INSTALLED_APPS,
    *FILES_INSTALLED_APPS,
    *FLAGS_INSTALLED_APPS,
    *APIKEYS_INSTALLED_APPS,
    # The transports beside REST. Both are installed whether or not they are
    # published: `generateproto` and the schema check have to be able to run in a
    # deployment that serves neither.
    "strawberry_django",
    "django_socio_grpc",
]

# django-socio-grpc calls the hook once with the server it is starting, and
# `config.grpc` registers whichever apps this deployment installed.
GRPC_FRAMEWORK = {
    "ROOT_HANDLERS_HOOK": "config.grpc.grpc_handlers",
    "GRPC_CHANNEL_PORT": GRPC_PORT,
    # Asynchronous, and not only for throughput: on a synchronous server grpcio
    # hands the servicer a context whose trailing metadata is `None` until
    # something sets it, and django-socio-grpc reads it on every response. The
    # asyncio server starts it empty, which is what the library expects.
    "GRPC_ASYNC": True,
}

# Whether the admin loads the live script at all. Both feeds are optional apps
# and either one is enough: `infrastructure.common.adminlive` decides which
# sockets it opens, and `config/urls.py` mounts the view under the same
# condition.
ADMIN_LIVE_SCRIPTS = (
    ["infrastructure.common.adminlive.live_script_url"]
    if NOTIFICATIONS_INSTALLED_APPS or SUPPORT_INSTALLED_APPS
    else []
)

# The admin's appearance, all of it. The three callbacks are dotted paths rather
# than imports because settings are read before the app registry is ready, and
# each of them asks a question only the running project can answer: which apps
# are installed, whether this is production, and what the numbers are today.
UNFOLD = {
    "SITE_TITLE": "Django Ninja Starter",
    "SITE_HEADER": "Django Ninja Starter",
    "SITE_SUBHEADER": "Content, accounts and credentials",
    "SITE_SYMBOL": "rocket_launch",
    "SITE_URL": "/api/docs",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SHOW_BACK_BUTTON": True,
    "ENVIRONMENT": "infrastructure.common.adminui.environment_badge",
    "DASHBOARD_CALLBACK": "infrastructure.common.adminui.dashboard",
    "BORDER_RADIUS": "6px",
    "COLORS": {
        "primary": {
            "50": "oklch(97.1% 0.014 254)",
            "100": "oklch(93.2% 0.032 255)",
            "200": "oklch(88.2% 0.059 254)",
            "300": "oklch(80.9% 0.105 252)",
            "400": "oklch(70.7% 0.165 254)",
            "500": "oklch(62.3% 0.214 259)",
            "600": "oklch(54.6% 0.245 262)",
            "700": "oklch(48.8% 0.243 264)",
            "800": "oklch(42.4% 0.199 265)",
            "900": "oklch(37.9% 0.146 265)",
            "950": "oklch(28.2% 0.091 267)",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": "infrastructure.common.adminui.sidebar_navigation",
    },
    "COMMAND": {"search_models": True, "show_history": True},
    # The live corner: a bell with what is unanswered, and a toast when
    # something arrives, on every admin page rather than only on the screen that
    # owns the feed. Unfold resolves the entry per request; the view behind it
    # renders this deployment's socket paths into the script, and the list is
    # empty -- and the URL unmounted -- when no app publishes a socket.
    "SCRIPTS": ADMIN_LIVE_SCRIPTS,
}

MIDDLEWARE = [
    # First, so every line logged while serving a request carries its ID.
    "infrastructure.common.observability.request_id_middleware",
    "django.middleware.security.SecurityMiddleware",
    # Both do nothing until their settings below name something.
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "infrastructure.common.cors.cors_middleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Project-wide overrides win over any app's, which is what lets the
        # dashboard replace the admin's front page without depending on where
        # this project's apps happen to sit in INSTALLED_APPS.
        "DIRS": [BASE_DIR / "src" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": os.getenv("DJANGO_DB_ENGINE", "django.db.backends.sqlite3"),
        "NAME": os.getenv("DJANGO_DB_NAME", BASE_DIR / "db.sqlite3"),
        "USER": os.getenv("DJANGO_DB_USER", ""),
        "PASSWORD": os.getenv("DJANGO_DB_PASSWORD", ""),
        "HOST": os.getenv("DJANGO_DB_HOST", ""),
        "PORT": os.getenv("DJANGO_DB_PORT", ""),
    }
}

# The shared cache. Unset leaves Django's per-process default, so the throttle
# counters and the flag cache are each worker's own. A Redis URL shares them
# across workers, and `/health/ready` then checks it. Needs the `redis` extra.
CACHE_URL = os.getenv("DJANGO_CACHE_URL", "")
if CACHE_URL:
    if find_spec("redis") is None:
        raise ImproperlyConfigured("DJANGO_CACHE_URL needs the `redis` extra installed.")
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": CACHE_URL,
            # Without these a blackholed server hangs every request behind it.
            "OPTIONS": {"socket_connect_timeout": 5, "socket_timeout": 5},
        }
    }

# Structured logs. Unset leaves Django's logging exactly as it is. `text` or
# `json` sends everything to stderr with the request ID, plus one line per request.
LOG_FORMAT = os.getenv("DJANGO_LOG_FORMAT", "").lower()
LOG_LEVEL = os.getenv("DJANGO_LOG_LEVEL", "INFO").upper()
if LOG_FORMAT not in {"", "text", "json"}:
    raise ImproperlyConfigured("DJANGO_LOG_FORMAT must be one of: text, json (or empty)")
if LOG_FORMAT:
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {"request_id": {"()": "infrastructure.common.observability.RequestIdFilter"}},
        "formatters": {
            "text": {
                "class": "infrastructure.common.observability.TextFormatter",
                "format": "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s",
            },
            "json": {"()": "infrastructure.common.observability.JsonFormatter"},
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "filters": ["request_id"],
                "formatter": LOG_FORMAT,
            }
        },
        "root": {"handlers": ["console"], "level": LOG_LEVEL},
        # Django's own handlers would print these a second time.
        "loggers": {
            name: {"handlers": [], "level": LOG_LEVEL, "propagate": True}
            for name in ("django", "django.server")
        },
    }

# How long `manage.py prune` keeps what has expired or finished, in days. Zero,
# the default, keeps everything.
RETENTION_TOKENS_DAYS = int(os.getenv("DJANGO_RETENTION_TOKENS_DAYS", "0"))
RETENTION_AUTH_EVENTS_DAYS = int(os.getenv("DJANGO_RETENTION_AUTH_EVENTS_DAYS", "0"))
RETENTION_WEBHOOK_DELIVERIES_DAYS = int(os.getenv("DJANGO_RETENTION_WEBHOOK_DELIVERIES_DAYS", "0"))

# Browser origins allowed to call this API, exactly as the browser sends them
# (`https://app.example.com`). Empty sends no CORS header at all.
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("DJANGO_CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
if not all(re.fullmatch(r"https?://[^/*\s]+", origin) for origin in CORS_ALLOWED_ORIGINS):
    raise ImproperlyConfigured(
        "DJANGO_CORS_ALLOWED_ORIGINS takes whole origins such as https://app.example.com, "
        "comma-separated: no `*`, path or trailing slash."
    )
# Needed only when the browser must send cookies across origins.
CORS_ALLOW_CREDENTIALS = os.getenv("DJANGO_CORS_ALLOW_CREDENTIALS", "false").lower() == "true"

# Content Security Policy, written as the header is: `default-src 'self'; ...`.
# Empty sends none. Report-only logs violations in the browser without blocking.
_csp = {
    parts[0]: parts[1:] or True
    for parts in (part.split() for part in os.getenv("DJANGO_CSP_POLICY", "").split(";"))
    if parts
}
_csp_report_only = os.getenv("DJANGO_CSP_REPORT_ONLY", "false").lower() == "true"
SECURE_CSP = {} if _csp_report_only else _csp
SECURE_CSP_REPORT_ONLY = _csp if _csp_report_only else {}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Files that ship with the project itself, such as the landing page's vendored
# Three.js. Apps keep finding their own `static/` directories as before.
STATICFILES_DIRS = [BASE_DIR / "src" / "static"]
# Uploaded files, as opposed to files that ship with the code. Settings rather
# than constants because the two differ per deployment more than almost anything
# else here: a container mounts a volume, a platform points MEDIA_URL at a CDN,
# and a project on S3 overrides STORAGES and leaves both of these unused.
MEDIA_URL = os.getenv("DJANGO_MEDIA_URL", "media/")
MEDIA_ROOT = os.getenv("DJANGO_MEDIA_ROOT", "") or BASE_DIR / "media"
# Where uploaded files go. `filesystem` is MEDIA_ROOT; `s3` is a bucket through
# django-storages (`pip install 'django-storages[s3]'`), configured by the
# AWS_* variables below, which django-storages reads from these settings.
STORAGE_BACKEND = os.getenv("DJANGO_STORAGE_BACKEND", "filesystem").lower()
STORAGE_BACKENDS = {
    "filesystem": "django.core.files.storage.FileSystemStorage",
    "s3": "storages.backends.s3.S3Storage",
}
if STORAGE_BACKEND not in STORAGE_BACKENDS:
    raise ImproperlyConfigured(
        f"Unknown DJANGO_STORAGE_BACKEND: {STORAGE_BACKEND}. One of: {', '.join(STORAGE_BACKENDS)}."
    )
STORAGES = {
    "default": {"BACKEND": STORAGE_BACKENDS[STORAGE_BACKEND]},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
AWS_STORAGE_BUCKET_NAME = os.getenv("DJANGO_AWS_STORAGE_BUCKET_NAME", "")
AWS_S3_REGION_NAME = os.getenv("DJANGO_AWS_S3_REGION_NAME", "") or None
AWS_S3_ENDPOINT_URL = os.getenv("DJANGO_AWS_S3_ENDPOINT_URL", "") or None
AWS_ACCESS_KEY_ID = os.getenv("DJANGO_AWS_ACCESS_KEY_ID", "") or None
AWS_SECRET_ACCESS_KEY = os.getenv("DJANGO_AWS_SECRET_ACCESS_KEY", "") or None
# Private objects and signed URLs: these are people's files, not a public site.
AWS_DEFAULT_ACL = None
AWS_QUERYSTRING_AUTH = True
AWS_S3_FILE_OVERWRITE = False
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
