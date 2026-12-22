"""Everything this project holds about one account, as plain data.

Fields are listed rather than excluded, so a column added later (a hash, a
secret, somebody else's note) stays out until a person decides it belongs.
"""

from typing import Any

from infrastructure.accounts.erasure import find_model

# section: (app label, model, path from the row to the account, fields)
SECTIONS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "phone_numbers": ("auth_core", "PhoneNumber", "user", ("number", "is_verified", "created_at")),
    "sign_in_events": (
        "auth_core",
        "AuthEvent",
        "user",
        ("event_type", "method", "ip_address", "user_agent", "created_at"),
    ),
    "second_factors": (
        "auth_twofactor",
        "SecondFactor",
        "user",
        ("method", "destination", "confirmed_at"),
    ),
    "google_accounts": ("oauth_google", "GoogleAccount", "user", ("email", "display_name")),
    "apple_accounts": ("oauth_apple", "AppleAccount", "user", ("email", "display_name")),
    "microsoft_accounts": ("oauth_microsoft", "MicrosoftAccount", "user", ("email",)),
    "github_accounts": ("oauth_github", "GitHubAccount", "user", ("email", "login")),
    "consents": ("oauth_core", "OAuthConsent", "user", ("client__name", "granted_at")),
    "sliding_sessions": (
        "oauth_sliding",
        "SlidingToken",
        "user",
        ("issued_at", "expires_at", "issued_ip", "user_agent"),
    ),
    "sessions": (
        "oauth_session",
        "OAuthSession",
        "user",
        ("created_at", "expires_at", "ip_address", "user_agent"),
    ),
    "token_families": (
        "oauth_rotation",
        "TokenFamily",
        "user",
        ("created_at", "expires_at", "issued_ip", "user_agent"),
    ),
    "audit_entries": (
        "audit",
        "AuditEntry",
        "actor",
        ("action", "target_model", "target_id", "created_at"),
    ),
    "files": ("files", "StoredFile", "owner", ("id", "name", "content_type", "size", "created_at")),
    "notifications": (
        "notifications",
        "Notification",
        "recipient",
        ("subject", "body", "level", "created_at"),
    ),
    "notification_preferences": (
        "notifications",
        "NotificationPreference",
        "user",
        ("muted_levels", "updated_at"),
    ),
    "addresses": (
        "shop",
        "Address",
        "user",
        ("label", "full_name", "phone", "country", "province", "city", "postal_code", "line1"),
    ),
    "orders": (
        "shop",
        "Order",
        "user",
        ("number", "status", "currency", "total", "shipping_address", "note", "created_at"),
    ),
    "order_items": (
        "shop",
        "OrderItem",
        "order__user",
        ("order__number", "product_name", "quantity", "unit_price", "line_total"),
    ),
    "stock_alerts": ("shop", "StockAlert", "user", ("product__name", "created_at")),
    "returns": (
        "shop",
        "ReturnRequest",
        "order__user",
        ("order__number", "reason", "status", "staff_note", "created_at"),
    ),
    "cart": ("shop", "CartItem", "cart__user", ("product__name", "quantity")),
    "reviews": ("shop", "Review", "user", ("product__name", "rating", "title", "body")),
    "likes": ("shop", "ProductLike", "user", ("product__name", "created_at")),
    "wallet": ("wallet", "Wallet", "user", ("currency", "status", "created_at")),
    "wallet_entries": (
        "wallet",
        "WalletEntry",
        "wallet__user",
        (
            "kind",
            "amount",
            "currency",
            "status",
            "destination",
            "reference",
            "description",
            "created_at",
        ),
    ),
    "club": ("club", "Membership", "user", ("club__name", "status", "joined_at")),
    "xp": ("club", "XpAward", "membership__user", ("xp", "reason", "created_at")),
    "feature_flags": ("flags", "FlagOverride", "user", ("flag__key", "is_enabled")),
    "api_keys": (
        "apikeys",
        "ApiKey",
        "user",
        ("name", "prefix", "scopes", "created_at", "expires_at", "revoked_at", "last_used_at"),
    ),
    "webhooks": ("webhooks", "Endpoint", "owner", ("url", "events", "is_active", "created_at")),
    "support_tickets": (
        "support",
        "Ticket",
        "client",
        ("reference", "subject", "status", "rating_comment", "created_at"),
    ),
    "support_messages": (
        "support",
        "Message",
        "author",
        ("ticket__reference", "body", "created_at"),
    ),
}


def export(user: Any) -> dict[str, Any]:
    """The caller's own data. Sections of apps this project did not install are absent."""
    profile = getattr(user, "profile", None)
    data: dict[str, Any] = {
        "account": {
            "id": str(user.pk),
            "username": user.get_username(),
            "email": user.email,
            "date_joined": user.date_joined,
            "last_login": user.last_login,
        },
        "profile": {
            name: getattr(profile, name, None)
            for name in (
                "display_name",
                "avatar_url",
                "bio",
                "locale",
                "timezone",
                "date_of_birth",
                "marketing_opt_in",
            )
        },
    }
    for section, (label, name, owner, fields) in SECTIONS.items():
        model = find_model(label, name)
        if model is not None:
            rows = model._default_manager.filter(**{owner: user}).values(*fields)
            data[section] = list(rows)
    return data
