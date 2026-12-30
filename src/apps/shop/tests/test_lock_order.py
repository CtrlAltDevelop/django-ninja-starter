"""Two orders holding the same products must never wait on each other for ever."""

import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from django.db import close_old_connections, connection, transaction

from apps.shop.models import InventoryReservation, Order, OrderStatus, Payment, Product
from apps.shop.services import shop_service

HAS_ROW_LOCKS = connection.features.has_select_for_update


def _waiting_on_a_lock() -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pg_locks WHERE NOT granted")
        return bool(cursor.fetchone()[0])


@pytest.mark.skipif(not HAS_ROW_LOCKS, reason="this backend has no row locks to race for")
@pytest.mark.parametrize(
    ("status", "change"),
    [
        ("pending", lambda order: shop_service.cancel_order(order.user, order.number)),
        ("pending", lambda order: shop_service.settle_order(order)),
        ("paid", lambda order: shop_service.refund_order(order)),
    ],
)
def test_stock_is_locked_in_key_order_whatever_order_it_was_bought_in(
    transactional_db: None,
    alice: Any,
    laptops: Any,
    address: Any,
    shipping: Any,
    status: str,
    change: Callable[[Order], Any],
) -> None:
    """Checkout locks the lowest key first. These took the order's own line order, and
    a cancellation meeting a checkout for the same two things died of a deadlock."""
    low, high = sorted(
        (
            Product.objects.create(
                category=laptops, name=sku, slug=sku, sku=sku, price=1, status="active", stock=5
            )
            for sku in ("one", "two")
        ),
        key=lambda product: product.pk,
    )
    order = Order.objects.create(
        user=alice,
        currency="USD",
        status=status,
        subtotal=2,
        total=2,
        shipping_address=address.snapshot(),
        shipping_method=shipping,
    )
    Payment.objects.create(
        order=order,
        provider="manual",
        amount=2,
        currency="USD",
        status="pending" if status == "pending" else "succeeded",
    )
    # Reservations are read newest first, so this is the "wrong" way round.
    for product in (low, high):
        InventoryReservation.objects.create(order=order, product=product, quantity=1)
    failures: list[BaseException] = []

    def run() -> None:
        try:
            change(order)
        except BaseException as error:
            failures.append(error)
        finally:
            close_old_connections()
            connection.close()

    thread = threading.Thread(target=run)
    with transaction.atomic():
        Product.objects.select_for_update().get(pk=low.pk)
        thread.start()
        deadline = time.monotonic() + 10
        while not _waiting_on_a_lock() and time.monotonic() < deadline:
            time.sleep(0.02)
        # What a checkout does next. Refused at once if the other side holds it already.
        Product.objects.select_for_update(nowait=True).get(pk=high.pk)
    thread.join(10)

    assert failures == [] and not thread.is_alive()
    order.refresh_from_db()
    assert order.status != status and order.status in OrderStatus.values
