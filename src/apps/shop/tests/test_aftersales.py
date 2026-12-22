"""Back-in-stock alerts and return requests."""

from typing import Any

import pytest
from django.core import mail
from django.core.management import call_command
from django.test import Client

from apps.shop import aftersales
from apps.shop.models import Order, OrderStatus, Product, ReturnStatus
from apps.shop.services import ShopNotFound, ShopRefused
from apps.shop.tests.conftest import access_token


@pytest.fixture
def people(db: None, django_user_model: Any) -> dict[str, Any]:
    make = django_user_model.objects.create_user
    return {
        "a": make(username="a", email="a@example.test"),
        "b": make(username="b", email="b@example.test"),
        "staff": make(username="s", email="s@example.test", is_staff=True),
    }


def _order(user: Any, status: str = OrderStatus.SHIPPED) -> Order:
    # `bulk_create` skips `full_clean`, so no address or shipping method is needed.
    number = f"N{user.pk.hex[:8]}"
    Order.objects.bulk_create(
        [Order(user=user, number=number, currency="GBP", status=status, subtotal=1, total=1)]
    )
    return Order.objects.get(number=number)


def _told(user: Any) -> int:
    from django.apps import apps

    if apps.is_installed("apps.notifications"):
        from apps.notifications.models import Notification

        return Notification.objects.filter(recipient=user).count()
    return len(mail.outbox)


def test_a_watcher_is_told_once_when_stock_returns(laptop: Product, people: Any) -> None:
    product = laptop
    Product.objects.filter(pk=product.pk).update(
        stock=0, has_variants=False, track_inventory=True, allow_backorder=False
    )
    product.offers.all().delete()
    aftersales.watch(people["a"], product.slug)

    call_command("shop_stock_alerts")
    assert _told(people["a"]) == 0

    Product.objects.filter(pk=product.pk).update(stock=3)
    assert aftersales.send_stock_alerts() == 1
    assert aftersales.send_stock_alerts() == 0
    assert _told(people["a"]) == 1
    assert aftersales.alerts(people["b"]) == []
    with pytest.raises(ShopRefused):
        aftersales.watch(people["a"], product.slug)
    with pytest.raises(ShopNotFound):
        aftersales.unwatch(people["b"], product.slug)


def test_returns_are_owned_and_decided_by_staff_only(people: Any) -> None:
    order = _order(people["a"])
    with pytest.raises(ShopNotFound):
        aftersales.request_return(people["b"], order.number, "broken")
    made = aftersales.request_return(people["a"], order.number, "broken")
    with pytest.raises(ShopRefused):
        aftersales.request_return(people["a"], order.number, "again")

    for call in (
        lambda: aftersales.decide_return(people["a"], made["id"], True),
        lambda: aftersales.return_queue(people["a"]),
    ):
        with pytest.raises(ShopNotFound):
            call()
    assert aftersales.returns(people["b"]) == []

    assert [r["id"] for r in aftersales.return_queue(people["staff"])] == [made["id"]]
    decided = aftersales.decide_return(people["staff"], made["id"], True, "ok")
    assert decided["status"] == ReturnStatus.APPROVED
    with pytest.raises(ShopRefused):
        aftersales.decide_return(people["staff"], made["id"], False)
    order.refresh_from_db()
    assert order.status == OrderStatus.SHIPPED


def test_an_unshipped_order_cannot_be_returned(people: Any) -> None:
    order = _order(people["a"], OrderStatus.PENDING)

    with pytest.raises(ShopRefused):
        aftersales.request_return(people["a"], order.number, "changed my mind")


def test_returns_over_rest(people: Any) -> None:
    order = _order(people["a"])
    client = Client()
    auth = {"HTTP_AUTHORIZATION": f"Bearer {access_token(people['a'])}"}
    url = f"/api/v1/shop/orders/{order.number}/returns"

    assert client.post(url, {"reason": "x"}, content_type="application/json").status_code == 401
    made = client.post(url, {"reason": "x"}, content_type="application/json", **auth)
    assert made.status_code == 201, made.content
    assert client.get("/api/v1/shop/returns/queue", **auth).status_code == 404
    assert client.get("/api/v1/shop/returns", **auth).json()["data"][0]["reason"] == "x"
