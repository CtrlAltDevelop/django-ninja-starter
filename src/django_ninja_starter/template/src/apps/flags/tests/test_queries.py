"""Evaluating everything costs the same however many flags there are."""

from typing import Any

from apps.flags import services
from apps.flags.models import Flag


def test_evaluate_all_does_not_query_per_flag(db: None, django_assert_num_queries: Any) -> None:
    for number in range(5):
        Flag.objects.create(key=f"f{number}", is_enabled=True)

    with django_assert_num_queries(3):  # keys, flags, overrides
        cold = services.evaluate_all(None)
    with django_assert_num_queries(1):  # keys
        warm = services.evaluate_all(None)

    assert cold == warm == [{"key": f"f{n}", "enabled": True, "variant": ""} for n in range(5)]


def test_listing_does_not_query_per_flag(operator: Any, django_assert_num_queries: Any) -> None:
    for number in range(5):
        flag = Flag.objects.create(key=f"f{number}")
        flag.overrides.create(user=operator, is_enabled=True)

    with django_assert_num_queries(2):  # flags, overrides
        rows = services.list_flags(operator)

    assert [len(row["overrides"]) for row in rows] == [1] * 5
