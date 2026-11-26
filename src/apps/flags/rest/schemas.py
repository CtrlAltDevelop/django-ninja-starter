"""What the flag routes take and return."""

from ninja import Field, Schema


class EvaluatedFlagOut(Schema):
    key: str
    enabled: bool


class OverrideOut(Schema):
    user_id: str
    is_enabled: bool


class FlagOut(Schema):
    key: str
    description: str
    is_enabled: bool
    rollout_percentage: int | None
    overrides: list[OverrideOut]


class FlagIn(Schema):
    description: str = ""
    is_enabled: bool = False
    rollout_percentage: int | None = Field(default=None, ge=0, le=100)


class OverrideIn(Schema):
    """``null`` clears the account's override, so the flag's own rules apply again."""

    enabled: bool | None


class DeletedOut(Schema):
    deleted: bool
