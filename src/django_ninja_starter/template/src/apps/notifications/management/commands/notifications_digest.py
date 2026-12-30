"""Mail unread notifications to the accounts that turned the digest on. Schedule it daily."""

from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.notifications.digest import send_digests


class Command(BaseCommand):
    help = "Mail each account that asked for a digest what it has not read yet."

    def handle(self, *args: Any, **options: Any) -> None:
        sent, failed = send_digests()
        self.stdout.write(f"Sent {sent} digest(s).")
        if failed:
            raise CommandError(f"{failed} digest(s) could not be sent; the next run retries them.")
