"""Tell shoppers their watched products are back. Run it from a scheduler."""

from typing import Any

from django.core.management.base import BaseCommand

from apps.shop.aftersales import send_stock_alerts


class Command(BaseCommand):
    help = "Notify shoppers whose watched products are back in stock."

    def handle(self, *args: Any, **options: Any) -> None:
        self.stdout.write(f"Sent {send_stock_alerts()} stock alerts.")
