"""A flag, and the per-account answers that override it."""

import re
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models

MAX_VARIANTS = 20
MAX_WEIGHT = 1000
VARIANT_NAME = re.compile(r"[-a-zA-Z0-9_]{1,50}")


def validate_variants(variants: Any) -> None:
    """``{name: weight}`` with at least two names, or empty for a plain on/off flag."""
    if not isinstance(variants, dict):
        raise ValidationError("Variants are an object of names and weights.")
    if variants and not 2 <= len(variants) <= MAX_VARIANTS:
        raise ValidationError(f"Give between 2 and {MAX_VARIANTS} variants, or none.")
    for name, weight in variants.items():
        if not VARIANT_NAME.fullmatch(name):
            raise ValidationError("A variant is 1-50 letters, digits, hyphens or underscores.")
        if type(weight) is not int or not 1 <= weight <= MAX_WEIGHT:
            raise ValidationError(f"A variant's weight is between 1 and {MAX_WEIGHT}.")


class Flag(models.Model):
    """One feature switch.

    Evaluated in order: an override for the account wins; then ``staff_preview``
    lets staff in; otherwise a flag that is off, or outside its dates, is off;
    otherwise ``rollout_percentage`` (when set) admits that share of accounts,
    bucketed by a stable hash of the account and the key.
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
    starts_at = models.DateTimeField(
        null=True, blank=True, help_text="Off until then, whatever the switch says."
    )
    ends_at = models.DateTimeField(null=True, blank=True, help_text="Off again from then on.")
    staff_preview = models.BooleanField(
        default=False,
        db_default=False,
        help_text="On for staff before it is on for anybody else.",
    )
    variants = models.JSONField(
        default=dict,
        db_default={},
        blank=True,
        validators=[validate_variants],
        help_text='Weighted groups for an experiment: {"control": 50, "blue": 50}.',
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

    def clean(self) -> None:
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError("A flag cannot end before it starts.")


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
