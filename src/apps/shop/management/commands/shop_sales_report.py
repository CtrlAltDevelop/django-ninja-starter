"""What sold, as CSV on standard output.

manage.py shop_sales_report --since 2027-01-01 --until 2027-01-31 > january.csv
manage.py shop_sales_report --since 2027-01-01 --by product
"""

from datetime import date
from typing import Any, TextIO, cast

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from apps.shop import reports
from infrastructure.common.csv_export import write_csv


class Command(BaseCommand):
    help = "Print paid, unrefunded sales between two days as CSV, by day or by product."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--since", type=date.fromisoformat, required=True)
        parser.add_argument("--until", type=date.fromisoformat, help="Included. Today by default.")
        parser.add_argument("--by", choices=("day", "product"), default="day")

    def handle(self, *args: Any, **options: Any) -> None:
        since, until = options["since"], options["until"] or timezone.localdate()
        if until < since:
            raise CommandError("--until is before --since.")
        columns: tuple[str, ...]
        if options["by"] == "day":
            columns, rows = reports.DAY_COLUMNS, reports.sales_by_day(since, until)
        else:
            columns, rows = reports.PRODUCT_COLUMNS, reports.sales_by_product(since, until)
        write_csv(cast(TextIO, self.stdout), columns, rows)
