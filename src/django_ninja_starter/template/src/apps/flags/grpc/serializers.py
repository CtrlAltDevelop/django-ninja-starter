"""The nested messages the flags service answers with."""

from rest_framework import serializers


class EvaluatedFlag(serializers.Serializer[dict[str, object]]):
    key = serializers.CharField()
    enabled = serializers.BooleanField()


class FlagOverride(serializers.Serializer[dict[str, object]]):
    user_id = serializers.CharField()
    is_enabled = serializers.BooleanField()


class Flag(serializers.Serializer[dict[str, object]]):
    """``rollout_percentage`` is -1 on the wire when the flag has none."""

    key = serializers.CharField()
    description = serializers.CharField()
    is_enabled = serializers.BooleanField()
    rollout_percentage = serializers.IntegerField()
    overrides = FlagOverride(many=True)
