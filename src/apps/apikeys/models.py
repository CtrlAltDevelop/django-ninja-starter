"""A credential for a script or a service, limited to the scopes it was given."""

import uuid

from django.conf import settings
from django.db import models


class ApiKey(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_keys"
    )
    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=12, help_text="The start of the key, to tell keys apart.")
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    scopes = models.JSONField(default=list)
    allowed_ips = models.JSONField(
        default=list,
        db_default=[],
        blank=True,
        help_text="Addresses and CIDR ranges the key works from. Empty means anywhere.",
    )
    requests_per_hour = models.PositiveIntegerField(
        default=0, db_default=0, help_text="Uses allowed in an hour. 0 is no limit."
    )
    expires_at = models.DateTimeField()
    expiry_warned_at = models.DateTimeField(null=True, blank=True, editable=False)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "API key"

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix})"
