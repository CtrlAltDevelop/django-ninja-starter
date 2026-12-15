"""Staff can see keys and delete a leaked one; only the owner makes them."""

from typing import Any

from django.contrib import admin
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from apps.apikeys.models import ApiKey


@admin.register(ApiKey)
class ApiKeyAdmin(ModelAdmin):
    read_only_admin = True
    list_display = ["name", "prefix", "user", "expires_at", "revoked_at", "last_used_at"]
    search_fields = ["name", "prefix"]
    exclude = ("key_hash",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
