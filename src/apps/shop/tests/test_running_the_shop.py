"""Coupon limits, reordering, filters, reports, and orders nobody paid."""

import csv
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from typing import Any
from unittest import mock

import pytest
from django.core.management import CommandError, call_command
from django.test import Client
from django.utils import timezone

from apps.shop import aftersales, reports
from apps.shop.models import (
    Coupon,
    Order,
    OrderStatus,
    Product,
    ProductOffer,
    Review,
    ReviewStatus,
    StockAlert,
)
from apps.shop.services import ShopNotFound, ShopRefused, shop_service
from apps.shop.tests.conftest import bearer


@pytest.fixture
def staff(db: None, django_user_model: Any) -> Any:
    return django_user_model.objects.create_user(
        username="staff", email="staff@example.test", is_staff=True
    )


@pytest.fixture
def buy(alice: Any, laptop: Product, address: Any, shipping: Any, settings: Any) -> Any:
    settings.SHOP_PAYMENT_PROVIDER = "manual"

    def _buy(coupon: str = "", quantity: int = 1) -> Order:
        shop_service.add_to_cart(alice, laptop.slug, quantity=quantity)
        return shop_service.checkout(
            alice, address_id=address.pk, shipping_method_id=shipping.pk, coupon_code=coupon
        )

    return _buy


def _age(order: Order, hours: int) -> None:
    Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(hours=hours))


def test_a_coupon_stops_at_its_limit_for_one_customer(
    buy: Any, alice: Any, bob: Any, coupon: Coupon, laptop: Product
) -> None:
    Coupon.objects.update(per_customer_limit=1)
    first = buy(coupon.code)
    shop_service.add_to_cart(alice, laptop.slug)
    assert not shop_service.preview_coupon(alice, coupon.code)["is_valid"]
    with pytest.raises(ShopRefused):
        buy(coupon.code)
    shop_service.add_to_cart(bob, laptop.slug)
    assert shop_service.preview_coupon(bob, coupon.code)["is_valid"]

    shop_service.cancel_order(alice, first.number)

    assert shop_service.preview_coupon(alice, coupon.code)["is_valid"]


def test_an_old_order_goes_back_in_the_basket(
    buy: Any, alice: Any, bob: Any, laptop: Product, tshirt: Product, medium: Any
) -> None:
    shop_service.add_to_cart(alice, tshirt.slug, variant_id=medium.pk)
    order = buy(quantity=2)
    Product.objects.filter(pk=laptop.pk).update(price=Decimal("999.00"))
    medium.stock = 0
    medium.save()

    result = shop_service.reorder(alice, order.number)

    (line,) = result["cart"]["items"]
    assert (line["product"], line["quantity"]) == (laptop.slug, 2)
    assert line["unit_price"]["amount"] == Decimal("999.00")
    assert result["skipped"] == [{"name": "Plain tee", "reason": "That is out of stock."}]
    with pytest.raises(ShopNotFound):
        shop_service.reorder(bob, order.number)


def test_orders_are_listed_by_status(buy: Any, alice: Any) -> None:
    paid, pending = buy(), buy()
    shop_service.settle_order(paid)

    page = shop_service.orders(alice, status="pending")

    assert [row["number"] for row in page["items"]] == [pending.number]
    assert page["total"] == 1 and shop_service.orders(alice)["total"] == 2
    with pytest.raises(ShopRefused):
        shop_service.orders(alice, status="lost")


def test_reviews_break_down_by_rating(laptop: Product, django_user_model: Any) -> None:
    for number, rating in enumerate((5, 5, 3)):
        user = django_user_model.objects.create_user(username=f"r{number}")
        Review.objects.create(
            product=laptop, user=user, rating=rating, status=ReviewStatus.APPROVED
        )
    hidden = django_user_model.objects.create_user(username="hidden")
    Review.objects.create(product=laptop, user=hidden, rating=1, status=ReviewStatus.PENDING)

    page = shop_service.reviews(laptop.slug, rating=5)

    assert page["total"] == len(page["items"]) == 2
    assert {row["rating"]: row["count"] for row in page["breakdown"]} == {
        5: 2,
        4: 0,
        3: 1,
        2: 0,
        1: 0,
    }
    with pytest.raises(ShopRefused):
        shop_service.reviews(laptop.slug, rating=6)


def test_low_stock_lists_every_kind_of_shelf_to_staff(
    staff: Any, alice: Any, laptop: Product, tshirt: Product, undercut: ProductOffer
) -> None:
    Product.objects.filter(pk=laptop.pk).update(stock=4)

    rows = reports.low_stock(staff)

    assert [(row["sku"], row["stock"], row["seller"]) for row in rows] == [
        ("TEE-L", 0, ""),
        ("FB-14", 2, "Bargain Bin"),
        ("TEE-M", 3, ""),
        ("FB-14", 4, ""),
    ]
    Product.objects.filter(pk=laptop.pk).update(track_inventory=False)
    assert {row["product"] for row in reports.low_stock(staff)} == {tshirt.slug}
    with pytest.raises(ShopNotFound):
        reports.low_stock(alice)


def _report(*args: str) -> list[dict[str, str]]:
    out = StringIO()
    call_command("shop_sales_report", *args, stdout=out)
    return list(csv.DictReader(StringIO(out.getvalue())))


def test_the_sales_report_counts_what_was_paid_and_kept(buy: Any, laptop: Product) -> None:
    Product.objects.filter(pk=laptop.pk).update(name="=cmd()")
    kept, refunded, unpaid = buy(), buy(), buy()
    for order in (kept, refunded):
        shop_service.settle_order(order)
    refunded.refresh_from_db()
    shop_service.refund_order(refunded)
    today = timezone.localdate().isoformat()

    (day,) = _report("--since", today)
    (product,) = _report("--since", today, "--by", "product")

    assert (day["day"], day["orders"]) == (today, "1")
    assert Decimal(day["revenue"]) == kept.total and unpaid.status == OrderStatus.PENDING
    assert product["name"] == "'=cmd()" and product["units"] == "1"
    assert _report("--since", "2020-01-01", "--until", "2020-01-02") == []
    with pytest.raises(CommandError):
        _report("--since", "2020-01-02", "--until", "2020-01-01")


def test_only_old_unpaid_orders_are_cancelled_and_restocked(
    buy: Any, laptop: Product, django_capture_on_commit_callbacks: Any
) -> None:
    old, recent, paid = buy(), buy(), buy()
    shop_service.settle_order(paid)
    _age(old, 49)
    _age(paid, 49)

    def run(*args: str) -> str:
        out = StringIO()
        with django_capture_on_commit_callbacks(execute=True):
            call_command("shop_cancel_unpaid", "--hours=48", *args, stdout=out)
        return out.getvalue().strip()

    assert run("--dry-run") == "Would cancel 1 unpaid order(s)."
    with mock.patch.object(aftersales, "_tell") as told:
        assert run() == "Cancelled 1 unpaid order(s)."
    assert run() == "Cancelled 0 unpaid order(s)."

    assert told.call_args.args[0] == old.user
    statuses = dict(Order.objects.values_list("pk", "status"))
    assert statuses == {old.pk: "cancelled", recent.pk: "pending", paid.pk: "paid"}
    laptop.refresh_from_db()
    assert laptop.stock == 3
    with pytest.raises(CommandError):
        call_command("shop_cancel_unpaid", "--hours=0")


def test_an_order_paid_since_it_was_listed_is_left_alone(buy: Any) -> None:
    order = buy()
    shop_service.settle_order(order)

    assert shop_service.cancel_if_unpaid(order.pk, before=timezone.now()) is None


def test_one_order_that_will_not_cancel_does_not_stop_the_rest(buy: Any) -> None:
    for order in (buy(), buy()):
        _age(order, 5)
    real = shop_service._return_coupon

    with mock.patch.object(shop_service, "_return_coupon", side_effect=[OSError, mock.DEFAULT]):
        assert aftersales.cancel_unpaid(timezone.now()) == 1
    assert real is not None and Order.objects.filter(status="pending").count() == 1


def test_curated_and_related_prices_are_the_ones_the_product_page_shows(
    laptop: Product, undercut: ProductOffer, staff_picks: Any, laptops: Any
) -> None:
    """Both quoted the shop's own price while the page and the basket charged the cheaper offer."""
    other = Product.objects.create(
        category=laptops, name="Other", slug="other", sku="O", price=1, status="active", stock=1
    )

    page = shop_service.product(laptop.slug)["price"]["amount"]

    (picked,) = shop_service.collection(staff_picks.slug)["products"]
    (related,) = shop_service.related(other.slug)
    assert picked["price"]["amount"] == related["price"]["amount"] == page == Decimal("1100.00")


def test_one_refused_alert_does_not_hold_up_the_others(
    laptop: Product, alice: Any, bob: Any
) -> None:
    """The oldest alert to an address the mail server refuses used to end every run."""
    StockAlert.objects.create(user=alice, product=laptop)
    StockAlert.objects.create(user=bob, product=laptop)

    with mock.patch.object(aftersales, "_tell", side_effect=[OSError("refused"), True]):
        assert aftersales.send_stock_alerts() == 1

    assert StockAlert.objects.get(notified_at=None).user == alice


def test_a_mail_server_that_is_down_does_not_undo_a_decision(
    alice: Any, staff: Any, buy: Any, django_capture_on_commit_callbacks: Any
) -> None:
    order = buy()
    Order.objects.filter(pk=order.pk).update(status=OrderStatus.SHIPPED)
    made = aftersales.request_return(alice, order.number, "broken")

    with (
        mock.patch.object(aftersales, "_tell", side_effect=OSError("down")),
        django_capture_on_commit_callbacks(execute=True),
    ):
        aftersales.decide_return(staff, made["id"], True)

    assert aftersales.returns(alice)[0]["status"] == "approved"


def test_the_sale_page_loads_only_the_rows_it_shows(
    laptop: Product, sale: Any, django_assert_max_num_queries: Any
) -> None:
    sale.applies_to_all = True
    sale.save()
    for number in range(30):
        Product.objects.create(
            category=laptop.category,
            name=f"P{number:02}",
            slug=f"p{number}",
            sku=f"P{number}",
            price=10 + number,
            status="active",
            stock=1,
        )

    with django_assert_max_num_queries(16):
        page = shop_service.products(on_sale=True, sort="price_low", limit=5, offset=5)

    assert [row["name"] for row in page["items"]] == [f"P{number:02}" for number in range(5, 10)]
    assert page["total"] == 31


def test_over_rest(alice: Any, staff: Any, buy: Any, laptop: Product) -> None:
    order = buy()
    client, base = Client(), "/api/v1/shop"

    mine = client.get(f"{base}/orders?status=pending", **bearer(alice)).json()["data"]
    assert mine["total"] == 1
    assert client.get(f"{base}/orders?status=x", **bearer(alice)).status_code == 400
    again = client.post(f"{base}/orders/{order.number}/reorder", **bearer(alice))
    assert again.json()["data"]["cart"]["unit_count"] == 1, again.content
    assert client.get(f"{base}/stock/low", **bearer(alice)).status_code == 404
    low = client.get(f"{base}/stock/low", **bearer(staff)).json()["data"]
    assert low[0]["product"] == laptop.slug
    reviews = client.get(f"{base}/products/{laptop.slug}/reviews?rating=5")
    assert len(reviews.json()["data"]["breakdown"]) == 5
