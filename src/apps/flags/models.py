"""A flag, and the per-account answers that override it."""

from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models


class Flag(models.Model):
    """One feature switch.

    Evaluated in order: an override for the account wins; otherwise a flag that
    is off is off; otherwise ``rollout_percentage`` (when set) admits that share
    of accounts, bucketed by a stable hash of the account and the key.
    """

    key = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_enabled = models.BooleanField(default=False, help_text="The global switch.")
    rollout_percentage = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MaxValueValidator(100)],
        help_text="Empty means everybody once the switch is on; 0-100 admits that share.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rollout_percentage__lte=100),
                name="flags_rollout_at_most_100",
            )
        ]

    def __str__(self) -> str:
        return self.key


class FlagOverride(models.Model):
    """One account's answer for one flag, whatever the switch and the rollout say."""

    flag = models.ForeignKey(Flag, on_delete=models.CASCADE, related_name="overrides")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="flag_overrides"
    )
    is_enabled = models.BooleanField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["flag", "user"], name="flags_one_override_per_user")
        ]

    def __str__(self) -> str:
        return f"{self.flag.key} for {self.user_id}: {'on' if self.is_enabled else 'off'}"
