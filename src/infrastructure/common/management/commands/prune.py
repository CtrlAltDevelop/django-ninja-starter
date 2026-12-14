"""Delete expired tokens, old sign-in events and finished webhook deliveries.

Every window is zero by default, which keeps everything: nothing here runs on
its own, and nothing is deleted until a deployment says how long to keep it.
Schedule it once a window is set. The audit log is never pruned.

    manage.py prune --dry-run  # count without deleting
    manage.py prune
"""

from datetime import datetime, timedelta
from typing import Any

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db.models import Q, QuerySet
from django.utils import timezone

# Category to the setting holding its window in days.
CATEGORIES: dict[str, str] = {
    "tokens": "RETENTION_TOKENS_DAYS",
    "auth events": "RETENTION_AUTH_EVENTS_DAYS",
    "webhook deliveries": "RETENTION_WEBHOOK_DELIVERIES_DAYS",
}


def _expired(cutoff: datetime) -> Q:
    return Q(expires_at__lt=cutoff)


def _querysets(category: str, cutoff: datetime) -> list[QuerySet[Any]]:
    """The rows of one category that are old enough, in the apps that are installed.

    Children come before their parents, so each count is what that line removes.
    """
    old = Q(created_at__lt=cutoff)
    targets: dict[str, list[tuple[str, str, Q]]] = {
        "tokens": [
            ("oauth_sliding", "SlidingToken", _expired(cutoff)),
            ("oauth_session", "SessionAccessToken", _expired(cutoff)),
            ("oauth_session", "OAuthSession", _expired(cutoff)),
            ("oauth_rotation", "RotatingAccessToken", _expired(cutoff)),
            ("oauth_rotation", "TokenFamily", _expired(cutoff)),
            ("oauth_core", "OAuthAuthorizationCode", _expired(cutoff)),
            ("oauth_core", "SocialLoginAttempt", _expired(cutoff)),
        ],
        "auth events": [
            ("auth_core", "AuthEvent", old),
            ("oauth_core", "OAuthAuditEvent", old),
        ],
        "webhook deliveries": [("webhooks", "Delivery", old & ~Q(status="pending"))],
    }
    found = []
    for label, name, condition in targets[category]:
        try:
            model = apps.get_model(label, name)
        except LookupError:
            continue
        rows = model._default_manager.filter(condition)
        if name == "TokenFamily":
            # A family outliving its own date through a later token is still in use.
            rows = rows.exclude(refresh_tokens__expires_at__gte=cutoff).exclude(
                access_tokens__expires_at__gte=cutoff
            )
        found.append(rows)
    return found


class Command(BaseCommand):
    help = "Delete expired tokens, auth events and webhook deliveries past their retention."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--dry-run", action="store_true", help="Count, and delete nothing.")

    def handle(self, *args: Any, **options: Any) -> None:
        windows = {name: getattr(settings, setting) for name, setting in CATEGORIES.items()}
        negative = [CATEGORIES[name] for name, days in windows.items() if days < 0]
        if negative:
            raise CommandError(f"A retention window cannot be negative: {', '.join(negative)}")
        for category, days in windows.items():
            if not days:
                self.stdout.write(
                    f"{category}: retention is off (DJANGO_{CATEGORIES[category]}=0)."
                )
                continue
            for rows in _querysets(category, timezone.now() - timedelta(days=days)):
                count = rows.count()
                if not options["dry_run"] and count:
                    rows.model._default_manager.filter(pk__in=rows.values("pk")).delete()
                verb = "Would delete" if options["dry_run"] else "Deleted"
                self.stdout.write(f"{verb} {count} {rows.model._meta.label} row(s).")
