"""Staff edit flags and their overrides here; saving clears the cache through signals."""

from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.flags.models import Flag, FlagOverride


class FlagOverrideInline(TabularInline):
    model = FlagOverride
    extra = 0
    autocomplete_fields = ["user"]


@admin.register(Flag)
class FlagAdmin(ModelAdmin):
    list_display = ["key", "is_enabled", "rollout_percentage", "starts_at", "ends_at", "updated_at"]
    list_filter = ["is_enabled", "staff_preview"]
    search_fields = ["key", "description"]
    inlines = [FlagOverrideInline]
