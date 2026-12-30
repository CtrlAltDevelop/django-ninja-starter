"""The nested messages the API key service answers with."""

from rest_framework import serializers


class ApiKey(serializers.Serializer[dict[str, object]]):
    id = serializers.CharField()
    name = serializers.CharField()
    prefix = serializers.CharField()
    scopes = serializers.ListField(child=serializers.CharField())
    created_at = serializers.CharField()
    expires_at = serializers.CharField()
    revoked_at = serializers.CharField()
    last_used_at = serializers.CharField()
    allowed_ips = serializers.ListField(child=serializers.CharField())
    requests_per_hour = serializers.IntegerField()
