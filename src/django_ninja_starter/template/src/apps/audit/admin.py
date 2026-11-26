from django.contrib import admin

from apps.audit.models import AuditEntry
from infrastructure.common.admin import ReadOnlyAdmin


@admin.register(AuditEntry)
class AuditEntryAdmin(ReadOnlyAdmin):
    """Read-only: the log is appended to by code, never typed into."""

    list_display = ("created_at", "actor", "action", "target_model", "target_id", "ip")
    list_filter = ("action", "target_model")
    search_fields = ("target_id",)
    date_hierarchy = "created_at"
