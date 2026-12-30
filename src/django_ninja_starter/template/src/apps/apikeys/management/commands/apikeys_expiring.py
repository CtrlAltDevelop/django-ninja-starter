"""Mail the owners of API keys that expire soon. Schedule it daily."""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.apikeys.services import MAX_DAYS, warn_expiring


class Command(BaseCommand):
    help = "Warn the owner of each API key about to expire, once per key."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--days", type=int, default=7, help="How far ahead to look.")

    def handle(self, *args: Any, **options: Any) -> None:
        if not 1 <= options["days"] <= MAX_DAYS:
            raise CommandError(f"--days is between 1 and {MAX_DAYS}.")
        self.stdout.write(f"Sent {warn_expiring(options['days'])} expiry warnings.")
