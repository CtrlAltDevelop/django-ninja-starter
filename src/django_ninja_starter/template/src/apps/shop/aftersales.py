"""Back-in-stock alerts and return requests, shared by all three transports.

Refusals are the shop's own two: :class:`ShopNotFound` and :class:`ShopRefused`.
An account only ever sees its own rows; deciding a return is for staff.
"""

import logging
from datetime import datetime
from functools import partial
from typing import Any
from uuid import UUID

from django.apps import apps
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.shop.models import (
    Order,
    OrderStatus,
    Product,
    ReturnRequest,
    ReturnStatus,
    StockAlert,
)
from apps.shop.services import ShopNotFound, ShopRefused, shop_service

logger = logging.getLogger(__name__)

MAX_TEXT = 1000
MAX_ROWS = 200
#: An order can be sent back once it has left the shop.
RETURNABLE = (str(OrderStatus.SHIPPED), str(OrderStatus.COMPLETED))


def _alert_data(alert: StockAlert) -> dict[str, Any]:
    return {
        "product": alert.product.slug,
        "created_at": alert.created_at.isoformat(),
        "notified_at": alert.notified_at.isoformat() if alert.notified_at else "",
    }


def _product(slug: str) -> Product:
    product = Product.objects.live().filter(slug=slug).first()
    if product is None:
        raise ShopNotFound("No such product.")
    return product


def alerts(user: Any) -> list[dict[str, Any]]:
    rows = StockAlert.objects.filter(user=user).select_related("product")[:MAX_ROWS]
    return [_alert_data(alert) for alert in rows]


def watch(user: Any, slug: str) -> dict[str, Any]:
    """Ask to be told when ``slug`` is back. Asking again after being told re-arms it."""
    product = _product(slug)
    if product.in_stock:
        raise ShopRefused("That product is in stock already.")
    alert, _ = StockAlert.objects.update_or_create(
        user=user, product=product, defaults={"notified_at": None}
    )
    return _alert_data(alert)


def unwatch(user: Any, slug: str) -> None:
    deleted, _ = StockAlert.objects.filter(user=user, product__slug=slug).delete()
    if not deleted:
        raise ShopNotFound("You are not watching that product.")


def _tell(user: Any, subject: str, body: str) -> bool:
    """Reach one account by whatever this project has. ``False`` if it cannot."""
    if apps.is_installed("apps.notifications"):
        from apps.notifications.events import notify_user

        notify_user(user, subject, body=body)
        return True
    email = str(getattr(user, "email", "") or "")
    if not email:
        return False
    from django.core.mail import send_mail

    send_mail(subject, body, None, [email])
    return True


def _tell_later(user: Any, subject: str, body: str) -> None:
    """The same once the change is committed; a mail server that is down cannot undo it."""
    transaction.on_commit(partial(_tell, user, subject, body), robust=True)


def send_stock_alerts(limit: int = 500) -> int:
    """Tell everybody whose product is back. Run by a scheduler. Returns how many."""
    waiting = (
        StockAlert.objects.filter(notified_at__isnull=True, user__is_active=True)
        .select_related("user", "product")
        .prefetch_related("product__variants", "product__offers__seller")
        .order_by("created_at")
    )
    live = set(Product.objects.live().values_list("pk", flat=True))
    sent = 0
    for alert in waiting.iterator(chunk_size=200):
        if sent >= limit:
            break
        if alert.product_id not in live or not alert.product.in_stock:
            continue
        try:
            with transaction.atomic():
                # The conditional update is the claim: a second run finds nothing to do.
                claimed = StockAlert.objects.filter(pk=alert.pk, notified_at__isnull=True).update(
                    notified_at=timezone.now()
                )
                if claimed and _tell(
                    alert.user,
                    f"{alert.product.name} is back in stock",
                    f"{alert.product.name} can be ordered again.",
                ):
                    sent += 1
        except Exception:
            # One address the mail server refuses must not hold up everybody
            # behind it, today and on every run after. The claim is rolled back.
            logger.exception("Could not send stock alert %s", alert.pk)
    return sent


def cancel_unpaid(older_than: datetime) -> int:
    """Cancel orders placed before then and never paid, so their stock is for sale again.

    Run by a scheduler. Returns how many; an order that will not cancel is
    logged and does not stop the others.
    """
    due = Order.objects.filter(status=OrderStatus.PENDING, created_at__lt=older_than)
    cancelled = 0
    for order_id in list(due.order_by("created_at").values_list("pk", flat=True)):
        try:
            order = shop_service.cancel_if_unpaid(order_id, before=older_than)
        except Exception:
            logger.exception("Could not cancel unpaid order %s", order_id)
            continue
        if order is None:
            continue
        cancelled += 1
        _tell_later(
            order.user,
            f"Your order {order.number} was cancelled",
            "It was not paid in time. Order again if you still want it.",
        )
    return cancelled


def _return_data(row: ReturnRequest) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "order_number": row.order.number,
        "reason": row.reason,
        "status": str(row.status),
        "staff_note": row.staff_note,
        "created_at": row.created_at.isoformat(),
        "decided_at": row.decided_at.isoformat() if row.decided_at else "",
    }


def _require_staff(user: Any) -> None:
    if not getattr(user, "is_staff", False):
        raise ShopNotFound("No such return.")


def request_return(user: Any, number: str, reason: str) -> dict[str, Any]:
    reason = reason.strip()
    if not reason or len(reason) > MAX_TEXT:
        raise ShopRefused(f"Say why, in {MAX_TEXT} characters or fewer.")
    try:
        with transaction.atomic():
            order = Order.objects.select_for_update().filter(number=number, user=user).first()
            if order is None:
                raise ShopNotFound("No such order.")
            if order.status not in RETURNABLE:
                raise ShopRefused("Only a shipped or completed order can be returned.")
            if order.return_requests.exclude(status=ReturnStatus.REJECTED).exists():
                raise ShopRefused("A return for this order is already open or approved.")
            row = ReturnRequest.objects.create(order=order, reason=reason)
    except IntegrityError:
        raise ShopRefused("A return for this order is already open or approved.") from None
    return _return_data(row)


def returns(user: Any) -> list[dict[str, Any]]:
    rows = ReturnRequest.objects.filter(order__user=user).select_related("order")[:MAX_ROWS]
    return [_return_data(row) for row in rows]


def return_queue(user: Any, status: str = "requested") -> list[dict[str, Any]]:
    """Every account's returns in one state, oldest first. Staff only."""
    _require_staff(user)
    if status not in ReturnStatus.values:
        raise ShopRefused(f"status is one of: {', '.join(ReturnStatus.values)}.")
    rows = (
        ReturnRequest.objects.filter(status=status)
        .select_related("order")
        .order_by("created_at")[:MAX_ROWS]
    )
    return [_return_data(row) for row in rows]


def decide_return(
    user: Any, return_id: UUID | str, approve: bool, note: str = ""
) -> dict[str, Any]:
    """Approve or reject an open request. Refunding stays a separate staff action."""
    _require_staff(user)
    if len(note) > MAX_TEXT:
        raise ShopRefused(f"A note is {MAX_TEXT} characters or fewer.")
    with transaction.atomic():
        try:
            row = (
                ReturnRequest.objects.select_for_update(of=("self",))
                .select_related("order__user")
                .get(pk=UUID(str(return_id)))
            )
        except (ReturnRequest.DoesNotExist, ValueError):
            raise ShopNotFound("No such return.") from None
        if row.status != ReturnStatus.REQUESTED:
            raise ShopRefused("That return has been decided already.")
        row.status = ReturnStatus.APPROVED if approve else ReturnStatus.REJECTED
        row.staff_note, row.decided_by, row.decided_at = note.strip(), user, timezone.now()
        row.save()
        _tell_later(
            row.order.user,
            f"Your return for order {row.order.number} was {row.status}",
            row.staff_note,
        )
    return _return_data(row)
