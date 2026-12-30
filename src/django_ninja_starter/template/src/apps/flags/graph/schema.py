"""Feature flags over GraphQL. Fields are prefixed ``flag`` so the merge stays quiet."""

from datetime import datetime
from typing import Any

import strawberry
from strawberry.types import Info

from apps.flags import services
from apps.flags.errors import FlagError
from infrastructure.common.errors import ApiError
from infrastructure.common.graph.errors import require_caller, resolver
from infrastructure.common.identity import caller
from infrastructure.common.responses import ResponseTitle

TITLES = {
    403: ResponseTitle.FORBIDDEN,
    404: ResponseTitle.NOT_FOUND,
}


def _caller(info: Info[Any, Any]) -> Any:
    return require_caller(caller(info.context.request))


def _run(call: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return call(*args, **kwargs)
    except FlagError as refusal:
        raise ApiError(
            str(refusal),
            status=refusal.status,
            title=TITLES.get(refusal.status, ResponseTitle.VALIDATION_ERROR),
        ) from None


@strawberry.type
class EvaluatedFlagType:
    key: str
    enabled: bool
    variant: str


@strawberry.type
class FlagVariantType:
    name: str
    weight: int


@strawberry.input
class FlagVariantInput:
    name: str
    weight: int


@strawberry.type
class FlagOverrideType:
    user_id: str
    is_enabled: bool


@strawberry.type
class FlagType:
    key: str
    description: str
    is_enabled: bool
    rollout_percentage: int | None
    starts_at: str
    ends_at: str
    staff_preview: bool
    variants: list[FlagVariantType]
    overrides: list[FlagOverrideType]


def _flag(row: dict[str, Any]) -> FlagType:
    return FlagType(
        key=row["key"],
        description=row["description"],
        is_enabled=row["is_enabled"],
        rollout_percentage=row["rollout_percentage"],
        starts_at=row["starts_at"],
        ends_at=row["ends_at"],
        staff_preview=row["staff_preview"],
        variants=[FlagVariantType(name=n, weight=w) for n, w in sorted(row["variants"].items())],
        overrides=[FlagOverrideType(**override) for override in row["overrides"]],
    )


@strawberry.type
class Query:
    @strawberry.field(description="Every flag, evaluated for the caller.")
    @resolver
    def my_flags(self, info: Info[Any, Any]) -> list[EvaluatedFlagType]:
        return [EvaluatedFlagType(**row) for row in services.evaluate_all(_caller(info))]

    @strawberry.field(description="Every flag with its rules. Staff only.")
    @resolver
    def flags(self, info: Info[Any, Any]) -> list[FlagType]:
        return [_flag(row) for row in _run(services.list_flags, _caller(info))]


@strawberry.type
class Mutation:
    @strawberry.mutation(description="Create or replace a flag. Staff only.")
    @resolver
    def flag_save(
        self,
        info: Info[Any, Any],
        key: str,
        is_enabled: bool,
        rollout_percentage: int | None = None,
        description: str = "",
        starts_at: datetime | None = None,
        ends_at: datetime | None = None,
        staff_preview: bool = False,
        variants: list[FlagVariantInput] | None = None,
    ) -> FlagType:
        row = _run(
            services.save_flag,
            _caller(info),
            key,
            is_enabled=is_enabled,
            rollout_percentage=rollout_percentage,
            description=description,
            starts_at=starts_at,
            ends_at=ends_at,
            staff_preview=staff_preview,
            variants={item.name: item.weight for item in variants or []},
        )
        return _flag(row)

    @strawberry.mutation(description="Delete a flag. Staff only.")
    @resolver
    def flag_delete(self, info: Info[Any, Any], key: str) -> bool:
        _run(services.delete_flag, _caller(info), key)
        return True

    @strawberry.mutation(
        description="Pin a flag on or off for one account; null clears the pin. Staff only."
    )
    @resolver
    def flag_override(
        self, info: Info[Any, Any], key: str, user_id: str, enabled: bool | None
    ) -> FlagType:
        return _flag(_run(services.set_override, _caller(info), key, user_id, enabled))
