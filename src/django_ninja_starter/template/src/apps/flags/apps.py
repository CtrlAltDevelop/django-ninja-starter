"""The flags app. Saving or deleting a flag or an override clears its cache entry."""

from django.apps import AppConfig


class FlagsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.flags"
    label = "flags"
    verbose_name = "Feature flags"

    def ready(self) -> None:
        from apps.flags import signals  # noqa: F401
