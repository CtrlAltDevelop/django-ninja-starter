"""Delete an account by anonymising it, so records that must survive still resolve.

The user row stays: orders protect it, a wallet's history hangs off it and the
audit log names it. What identifies a person is removed or blanked around those
records. Every query here is filtered by the one account passed in.

A project that adds its own tables pointing at users has to add them here.
"""

from typing import Any

from django.apps import apps
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Model, Q

from infrastructure.accounts.models import Profile
from infrastructure.common.errors import ApiError

# (app label, model, field naming the account). Rows that are the account's own
# and nobody's record: they go. Skipped where the app is not installed.
OWNED_ROWS: tuple[tuple[str, str, str], ...] = (
    ("accounts", "EmailChange", "user"),
    ("auth_core", "PhoneNumber", "user"),
    ("auth_twofactor", "SecondFactor", "user"),
    ("auth_twofactor", "RecoveryCode", "user"),
    ("oauth_core", "OAuthConsent", "user"),
    ("oauth_core", "OAuthAuthorizationCode", "user"),
    ("oauth_core", "SocialLoginAttempt", "user"),
    ("oauth_google", "GoogleAccount", "user"),
    ("oauth_apple", "AppleAccount", "user"),
    ("oauth_microsoft", "MicrosoftAccount", "user"),
    ("oauth_github", "GitHubAccount", "user"),
    ("oauth_sliding", "SlidingToken", "user"),
    ("oauth_session", "OAuthSession", "user"),
    ("oauth_rotation", "TokenFamily", "user"),
    ("shop", "Cart", "user"),
    ("shop", "Address", "user"),
    ("shop", "Review", "user"),
    ("shop", "ProductLike", "user"),
    ("shop", "StockAlert", "user"),
    ("notifications", "Notification", "recipient"),
    ("notifications", "NotificationReceipt", "user"),
    ("notifications", "NotificationPreference", "user"),
    ("club", "Membership", "user"),
    ("flags", "FlagOverride", "user"),
    ("webhooks", "Endpoint", "owner"),
    ("support", "Participant", "user"),
    ("files", "StoredFile", "owner"),
    ("apikeys", "ApiKey", "user"),
)
# Their own `delete()` keeps a cached total in step, which a bulk delete skips.
DELETED_ONE_BY_ONE = {("shop", "Review"), ("shop", "ProductLike")}


def find_model(label: str, name: str) -> type[Model] | None:
    try:
        return apps.get_model(label, name)
    except LookupError:
        return None


def _rows(label: str, name: str, **filters: Any) -> Any | None:
    model = find_model(label, name)
    return None if model is None else model._default_manager.filter(**filters)


def _refuse_while_owed(user: Any) -> None:
    """Deleting must not strand money or leave a shop unable to deliver."""
    wallets = _rows("wallet", "Wallet", user=user)
    if wallets is not None:
        from apps.wallet.balances import balance_of

        for wallet in wallets.select_for_update():
            balance = balance_of(wallet)
            if balance.settled or balance.has_pending:
                raise ApiError(
                    "Empty your wallet and wait for pending movements before deleting.",
                    status=409,
                )
    orders = _rows("shop", "Order", user=user)
    if orders is not None and any(order.is_open for order in orders.select_for_update()):
        raise ApiError(
            "You have orders in progress. Delete the account once they finish.", status=409
        )


def _delete_support_history(user: Any) -> list[str]:
    """Remove the tickets the account opened; return the stored files they used."""
    tickets = _rows("support", "Ticket", client=user)
    if tickets is None:
        return []
    from apps.support.models import Attachment, Upload

    # What was never attached, and what hangs off a ticket about to go. Picked
    # before the delete, which cuts the link between an upload and its ticket.
    gone = Upload.objects.filter(
        Q(owner=user, attachment__isnull=True) | Q(attachment__message__ticket__client=user)
    )
    upload_ids = list(gone.values_list("pk", flat=True))
    urls = list(gone.values_list("url", flat=True))
    urls += Attachment.objects.filter(message__ticket__client=user).values_list("url", flat=True)
    tickets.delete()
    Upload.objects.filter(pk__in=upload_ids).delete()
    return urls


def _delete_stored(urls: list[str], root: str) -> None:
    """Support keeps URLs rather than storage keys, so the key is read back out of one."""
    from urllib.parse import unquote, urlsplit

    for url in urls:
        path = unquote(urlsplit(url).path)
        start = path.find(f"{root.strip('/')}/")
        if start >= 0:
            default_storage.delete(path[start:])


def _scrub_kept_records(user: Any) -> None:
    orders = _rows("shop", "Order", user=user)
    if orders is not None:
        for order in orders:
            # A queryset update: `save` revalidates the whole order, and an old one
            # whose shipping method has since been removed would fail that.
            country = order.shipping_address.get("country", "")
            orders.filter(pk=order.pk).update(shipping_address={"country": country}, note="")
    returns = _rows("shop", "ReturnRequest", order__user=user)
    if returns is not None:
        returns.update(reason="", staff_note="")
    for label, name in (("auth_core", "AuthEvent"), ("oauth_core", "OAuthAuditEvent")):
        events = _rows(label, name, user=user)
        if events is not None:
            blank: dict[str, Any] = {"ip_address": None, "user_agent": "", "metadata": {}}
            if name == "AuthEvent":
                blank["identifier_hash"] = ""
            events.update(**blank)
    sellers = _rows("shop", "Seller", owner=user)
    if sellers is not None:
        sellers.update(owner=None)
    wallets = _rows("wallet", "Wallet", user=user)
    if wallets is not None:
        wallets.update(status="closed")


def _anonymise(user: Any) -> None:
    Profile.objects.filter(user=user).update(
        display_name="",
        avatar_url="",
        bio="",
        locale="",
        timezone="",
        date_of_birth=None,
        marketing_opt_in=False,
    )
    setattr(user, user.USERNAME_FIELD, f"deleted-{user.pk.hex}")
    user.email = None
    user.email_verified_at = None
    user.is_active = user.is_staff = user.is_superuser = False
    user.last_login = None
    user.set_unusable_password()
    user.save()
    user.groups.clear()
    user.user_permissions.clear()


def erase(user: Any) -> None:
    """Anonymise ``user`` and remove what is theirs. All of it happens, or none of it."""
    with transaction.atomic():
        locked = type(user)._default_manager.select_for_update().get(pk=user.pk)
        _refuse_while_owed(locked)
        _scrub_kept_records(locked)
        support_files = _delete_support_history(locked)
        for label, name, field in OWNED_ROWS:
            rows = _rows(label, name, **{field: locked})
            if rows is None:
                continue
            if (label, name) in DELETED_ONE_BY_ONE:
                for row in rows:
                    row.delete()
            else:
                rows.delete()
        _anonymise(locked)
        entry = find_model("audit", "AuditEntry")
        if entry is not None:
            from apps.audit.services import record

            record(locked, "account.erased", locked)
        if support_files:
            from django.conf import settings

            transaction.on_commit(
                lambda: _delete_stored(support_files, settings.SUPPORT_UPLOAD_PATH)
            )
