"""Turn what the shop, the wallet and the club announce into webhook events.

Off unless `DJANGO_WEBHOOKS_APP_EVENTS` is on. Each app sends its signal after its
own transaction commits, so nothing that rolled back is ever queued. A payload
names ids and amounts, never an address, a note or a staff account.
"""

from collections.abc import Callable
from functools import partial
from typing import Any

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model

from apps.webhooks.services import emit

ENTRY_FIELDS = (
    "id",
    "kind",
    "direction",
    "method",
    "amount",
    "wallet_currency",
    "status",
    "reference",
    "created_at",
    "settled_at",
)


def _emit(user_id: Any, event: str, payload: dict[str, Any]) -> None:
    user = get_user_model()._default_manager.filter(pk=user_id).first() if user_id else None
    if user is not None:
        # `str` keeps an amount exact; a JSON number would not.
        emit(user, event, {k: v if isinstance(v, int) else str(v) for k, v in payload.items()})


def _on_shop(name: str, event: str, sender: Any, **kwargs: Any) -> None:
    if settings.WEBHOOKS_APP_EVENTS:
        row = dict(kwargs[name])
        _emit(row.pop("user_id"), event, row)


def _on_entry(event: str, sender: Any, entry: dict[str, Any], **kwargs: Any) -> None:
    if not settings.WEBHOOKS_APP_EVENTS:
        return
    from apps.wallet.models import WalletEntry

    owner = WalletEntry.objects.filter(pk=entry["id"]).values_list("wallet__user_id", flat=True)
    _emit(owner.first(), event, {field: entry[field] or "" for field in ENTRY_FIELDS})


def _on_level(sender: Any, membership: dict[str, Any], **kwargs: Any) -> None:
    if not settings.WEBHOOKS_APP_EVENTS:
        return
    from apps.club.models import Membership

    owner = Membership.objects.filter(pk=membership["id"]).values_list("user_id", flat=True)
    reached = kwargs.get("current") or {}
    payload = {
        "club": membership["club"]["slug"],
        "level": reached.get("name", ""),
        "position": reached.get("position", 0),
    }
    _emit(owner.first(), "club.level.changed", payload)


def _listen(signal: Any, receiver: Callable[..., None], event: str) -> None:
    # `weak=False`: nothing else holds on to a partial.
    signal.connect(receiver, weak=False, dispatch_uid=f"webhooks.{event}")


def connect() -> None:
    """Listen to whichever of the three apps is installed. Called from the app's `ready`."""
    if apps.is_installed("apps.shop"):
        from apps.shop import signals as shop

        _listen(shop.order_paid, partial(_on_shop, "order", "shop.order.paid"), "shop.order.paid")
        _listen(
            shop.review_published,
            partial(_on_shop, "review", "shop.review.published"),
            "shop.review.published",
        )
    if apps.is_installed("apps.wallet"):
        from apps.wallet import signals as wallet

        for verb in ("settled", "failed", "cancelled", "expired", "reversed"):
            event = f"wallet.entry.{verb}"
            _listen(getattr(wallet, f"entry_{verb}"), partial(_on_entry, event), event)
    if apps.is_installed("apps.club"):
        from apps.club import signals as club

        _listen(club.level_changed, _on_level, "club.level.changed")
