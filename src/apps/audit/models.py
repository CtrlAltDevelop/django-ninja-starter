"""One audit entry: who did what to which object, when, and from where.

Entries are append-only. ``save`` refuses to rewrite a stored row and ``delete``
refuses outright, so no transport and no admin screen can launder the record.
Bulk ``QuerySet.update``/``delete`` bypass this; nothing in the project calls them.
"""

import uuid
from typing import Any

from django.conf import settings
from django.db import models


class AuditEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_entries",
        help_text="Who made the change. Empty for the system, or an account since deleted.",
    )
    action = models.CharField(max_length=64, help_text="What was done, e.g. create or update.")
    target_model = models.CharField(max_length=128, help_text="app_label.model of the target.")
    target_id = models.CharField(max_length=64, help_text="Primary key of the target, as text.")
    changes = models.JSONField(default=dict, blank=True, help_text="Field -> [old, new].")
    ip = models.GenericIPAddressField(null=True, blank=True, help_text="The request's address.")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("target_model", "target_id"))]
        verbose_name_plural = "audit entries"

    def __str__(self) -> str:
        return f"{self.action} {self.target_model}:{self.target_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise PermissionError("Audit entries are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> Any:
        raise PermissionError("Audit entries are append-only.")
