"""What the people running the shop ask of it: what is running out, and what sold."""

from collections.abc import Iterable
from datetime import date
from typing import Any

from django.db.models import Count, F, QuerySet, Sum
from django.db.models.functions import TruncDate

from apps.shop.aftersales import MAX_ROWS
from apps.shop.models import (
    Order,
    OrderItem,
    PaymentStatus,
    Product,
    ProductOffer,
    ProductStatus,
    ProductVariant,
)
from apps.shop.services import ShopNotFound

DAY_COLUMNS = ("day", "orders", "goods", "discounts", "shipping", "tax", "revenue")
PRODUCT_COLUMNS = ("sku", "name", "units", "revenue")


def low_stock(user: Any) -> list[dict[str, Any]]:
    """Every shelf at or below its product's own threshold, emptiest first. Staff only.

    One row per thing somebody can restock: the product itself, a variant of it,
    or another seller's offer. Bounded, because the worst are at the top.
    """
    if not getattr(user, "is_staff", False):
        raise ShopNotFound("No such report.")
    counted = {"track_inventory": True, "status": ProductStatus.ACTIVE}
    own = Product.objects.filter(
        **counted, has_variants=False, stock__lte=F("low_stock_threshold")
    ).select_related("seller")
    through = {f"product__{name}": value for name, value in counted.items()}
    variants = ProductVariant.objects.filter(
        **through,
        product__has_variants=True,
        is_active=True,
        stock__lte=F("product__low_stock_threshold"),
    ).select_related("product__seller")
    offers = (
        ProductOffer.objects.live()
        .filter(**through, stock__lte=F("product__low_stock_threshold"))
        .select_related("product", "variant", "seller")
    )
    rows = [
        *(_shelf(row, row, row.sku, row.seller) for row in _emptiest(own)),
        *(_shelf(row.product, row, row.sku, row.product.seller) for row in _emptiest(variants)),
        *(
            _shelf(
                row.product,
                row,
                row.sku or (row.variant.sku if row.variant else row.product.sku),
                row.seller,
            )
            for row in _emptiest(offers)
        ),
    ]
    return sorted(rows, key=lambda row: (row["stock"], row["sku"]))[:MAX_ROWS]


def _emptiest(rows: QuerySet[Any]) -> QuerySet[Any]:
    return rows.order_by("stock", "pk")[:MAX_ROWS]


def _shelf(product: Product, row: Any, sku: str, seller: Any) -> dict[str, Any]:
    return {
        "product": product.slug,
        "name": product.name,
        "sku": sku,
        "seller": seller.name if seller else "",
        "stock": row.stock,
        "threshold": product.low_stock_threshold,
    }


def _paid(since: date, until: date) -> dict[str, Any]:
    """Orders whose money arrived in these days and was not given back."""
    return {
        "payments__status": PaymentStatus.SUCCEEDED,
        "payments__paid_at__date__gte": since,
        "payments__paid_at__date__lte": until,
    }


def sales_by_day(since: date, until: date) -> Iterable[dict[str, Any]]:
    return (
        Order.objects.filter(**_paid(since, until))
        .order_by()
        .values(day=TruncDate("payments__paid_at"))
        .annotate(
            orders=Count("pk"),
            goods=Sum("subtotal"),
            discounts=Sum("coupon_discount"),
            shipping=Sum("shipping_total"),
            tax=Sum("tax_total"),
            revenue=Sum("total"),
        )
        .order_by("day")
    )


def sales_by_product(since: date, until: date) -> Iterable[dict[str, Any]]:
    """Grouped by the code and name on the order lines, so a removed product still counts."""
    paid = {f"order__{name}": value for name, value in _paid(since, until).items()}
    return (
        OrderItem.objects.filter(**paid)
        .order_by()
        .values("sku", name=F("product_name"))
        .annotate(units=Sum("quantity"), revenue=Sum("line_total"))
        .order_by("-revenue", "sku")
    )
