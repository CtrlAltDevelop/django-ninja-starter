"""Drop a flag's cached definition whenever it, or one of its overrides, changes."""

from typing import Any

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.flags.models import Flag, FlagOverride
from apps.flags.services import forget


@receiver([post_save, post_delete], sender=Flag)
def _flag_changed(sender: Any, instance: Flag, **kwargs: Any) -> None:
    forget(instance.key)


@receiver([post_save, post_delete], sender=FlagOverride)
def _override_changed(sender: Any, instance: FlagOverride, **kwargs: Any) -> None:
    forget(Flag.objects.filter(pk=instance.flag_id).values_list("key", flat=True).first() or "")
