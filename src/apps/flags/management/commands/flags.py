"""Read and switch feature flags from a shell, where no signed-in staff account is needed.

manage.py flags                       # every flag
manage.py flags new-checkout --on --rollout 25
manage.py flags new-checkout --off
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.flags.errors import FlagError
from apps.flags.models import Flag
from apps.flags.services import KEY_PATTERN, change_flag


class Command(BaseCommand):
    help = "List feature flags, or switch one on, off or to a rollout percentage."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("key", nargs="?", help="The flag to change. Without it, list them.")
        switch = parser.add_mutually_exclusive_group()
        switch.add_argument("--on", action="store_true")
        switch.add_argument("--off", action="store_true")
        rollout = parser.add_mutually_exclusive_group()
        rollout.add_argument("--rollout", type=int, metavar="PERCENT")
        rollout.add_argument("--everybody", action="store_true", help="Drop the rollout.")
        parser.add_argument("--create", action="store_true", help="Make the flag if it is new.")

    def handle(self, *args: Any, **options: Any) -> None:
        fields: dict[str, Any] = {}
        if options["on"] or options["off"]:
            fields["is_enabled"] = options["on"]
        if options["rollout"] is not None or options["everybody"]:
            fields["rollout_percentage"] = options["rollout"]
        key = options["key"]
        if key is None:
            if fields or options["create"]:
                raise CommandError("Name the flag to change.")
            for flag in Flag.objects.all():
                self._show(flag)
            return
        if not fields and not options["create"]:
            found = Flag.objects.filter(key=key).first()
            if found is None:
                raise CommandError(f"No flag {key!r}.")
            self._show(found)
            return
        if options["create"] and not KEY_PATTERN.fullmatch(key):
            raise CommandError("A key is 1-100 letters, digits, hyphens or underscores.")
        try:
            self._show(change_flag(None, key, fields, create=options["create"]))
        except FlagError as refusal:
            raise CommandError(str(refusal)) from None

    def _show(self, flag: Flag) -> None:
        share = "" if flag.rollout_percentage is None else f" {flag.rollout_percentage}%"
        self.stdout.write(f"{flag.key}: {'on' if flag.is_enabled else 'off'}{share}")
