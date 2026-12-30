"""Cancel orders nobody paid, so their stock is for sale again. Run it from a scheduler."""

from datetime import timedelta
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from apps.shop.aftersales import cancel_unpaid
from apps.shop.models import Order, OrderStatus


class Command(BaseCommand):
    help = "Cancel orders that have waited too long for a payment and restock them."

    def add_arguments(self, parser: CommandParser) -> None:
        # Required rather than defaulted: a shop paid by bank transfer waits days.
        parser.add_argument("--hours", type=int, required=True, help="How long an order may wait.")
        parser.add_argument("--dry-run", action="store_true", help="Count, and cancel nothing.")

    def handle(self, *args: Any, **options: Any) -> None:
        if not 1 <= options["hours"] <= 24 * 365:
            raise CommandError("--hours is between 1 and 8760.")
        before = timezone.now() - timedelta(hours=options["hours"])
        if options["dry_run"]:
            due = Order.objects.filter(status=OrderStatus.PENDING, created_at__lt=before)
            self.stdout.write(f"Would cancel {due.count()} unpaid order(s).")
            return
        self.stdout.write(f"Cancelled {cancel_unpaid(before)} unpaid order(s).")
