"""What the flag routes take and return."""

from datetime import datetime

from ninja import Field, Schema


class EvaluatedFlagOut(Schema):
    key: str
    enabled: bool
    variant: str


class OverrideOut(Schema):
    user_id: str
    is_enabled: bool


class FlagOut(Schema):
    key: str
    description: str
    is_enabled: bool
    rollout_percentage: int | None
    starts_at: str
    ends_at: str
    staff_preview: bool
    variants: dict[str, int]
    overrides: list[OverrideOut]


class FlagIn(Schema):
    description: str = ""
    is_enabled: bool = False
    rollout_percentage: int | None = Field(default=None, ge=0, le=100)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    staff_preview: bool = False
    variants: dict[str, int] = {}


class OverrideIn(Schema):
    """``null`` clears the account's override, so the flag's own rules apply again."""

    enabled: bool | None


class DeletedOut(Schema):
    deleted: bool
