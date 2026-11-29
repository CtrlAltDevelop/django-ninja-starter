"""The message one audit entry travels as. ``changes`` is a JSON string."""

from rest_framework import serializers


class Entry(serializers.Serializer[dict[str, object]]):
    id = serializers.CharField()
    actor_id = serializers.CharField(allow_blank=True)
    action = serializers.CharField()
    target_model = serializers.CharField()
    target_id = serializers.CharField()
    changes = serializers.JSONField()
    ip = serializers.CharField(allow_blank=True)
    created_at = serializers.CharField()
