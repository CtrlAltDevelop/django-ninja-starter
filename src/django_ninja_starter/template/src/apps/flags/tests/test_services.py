from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser

from apps.flags import is_enabled as public_is_enabled
from apps.flags import services
from apps.flags.errors import FlagError, FlagNotFound, StaffOnly
from apps.flags.models import Flag, FlagOverride

pytestmark = pytest.mark.django_db


def test_an_unknown_flag_is_off(alice: Any) -> None:
    assert services.is_enabled("nope", alice) is False


def test_the_global_switch(alice: Any) -> None:
    flag = Flag.objects.create(key="beta", is_enabled=True)
    assert services.is_enabled("beta", alice) is True
    assert services.is_enabled("beta", AnonymousUser()) is True

    flag.is_enabled = False
    flag.save()
    assert services.is_enabled("beta", alice) is False


def test_an_override_beats_the_switch_both_ways(alice: Any, operator: Any) -> None:
    flag = Flag.objects.create(key="beta", is_enabled=False)
    FlagOverride.objects.create(flag=flag, user=alice, is_enabled=True)
    assert services.is_enabled("beta", alice) is True
    assert services.is_enabled("beta", operator) is False

    flag.is_enabled = True
    flag.save()
    FlagOverride.objects.filter(user=alice).update(is_enabled=False)
    services.forget("beta")  # `.update` sends no signal
    assert services.is_enabled("beta", alice) is False


def test_the_rollout_admits_roughly_its_share_and_is_stable() -> None:
    Flag.objects.create(key="half", is_enabled=True, rollout_percentage=50)
    users = [
        get_user_model().objects.create_user(username=f"u{n}", email=f"u{n}@example.test")
        for n in range(200)
    ]
    admitted = [user for user in users if services.is_enabled("half", user)]

    assert 60 < len(admitted) < 140
    assert all(services.is_enabled("half", user) for user in admitted)


def test_raising_the_rollout_keeps_everybody_already_in() -> None:
    flag = Flag.objects.create(key="grow", is_enabled=True, rollout_percentage=20)
    users = [
        get_user_model().objects.create_user(username=f"u{n}", email=f"u{n}@example.test")
        for n in range(50)
    ]
    before = {user.pk for user in users if services.is_enabled("grow", user)}
    flag.rollout_percentage = 60
    flag.save()
    after = {user.pk for user in users if services.is_enabled("grow", user)}

    assert before <= after


def test_a_partial_rollout_leaves_anonymous_callers_out() -> None:
    Flag.objects.create(key="half", is_enabled=True, rollout_percentage=99)
    assert services.is_enabled("half", AnonymousUser()) is False
    assert services.is_enabled("half", None) is False


def test_evaluation_is_cached_and_a_save_invalidates(
    alice: Any, django_assert_num_queries: Any
) -> None:
    flag = Flag.objects.create(key="beta", is_enabled=True)
    services.is_enabled("beta", alice)
    with django_assert_num_queries(0):
        assert services.is_enabled("beta", alice) is True

    flag.is_enabled = False
    flag.save()
    assert services.is_enabled("beta", alice) is False


def test_an_override_save_and_delete_invalidate(alice: Any) -> None:
    flag = Flag.objects.create(key="beta", is_enabled=False)
    assert services.is_enabled("beta", alice) is False
    override = FlagOverride.objects.create(flag=flag, user=alice, is_enabled=True)
    assert services.is_enabled("beta", alice) is True
    override.delete()
    assert services.is_enabled("beta", alice) is False


def test_the_package_level_shortcut(alice: Any) -> None:
    Flag.objects.create(key="beta", is_enabled=True)
    assert public_is_enabled("beta", alice) is True


def test_staff_operations_refuse_everybody_else(alice: Any) -> None:
    with pytest.raises(StaffOnly):
        services.list_flags(alice)
    with pytest.raises(StaffOnly):
        services.save_flag(alice, "x", is_enabled=True)


def test_staff_save_validates(operator: Any) -> None:
    with pytest.raises(FlagError):
        services.save_flag(operator, "bad key!", is_enabled=True)
    with pytest.raises(FlagError):
        services.save_flag(operator, "ok", is_enabled=True, rollout_percentage=101)


def test_set_override_and_clear(operator: Any, alice: Any) -> None:
    services.save_flag(operator, "beta", is_enabled=False)
    row = services.set_override(operator, "beta", str(alice.pk), True)
    assert row["overrides"] == [{"user_id": str(alice.pk), "is_enabled": True}]
    assert services.is_enabled("beta", alice) is True

    services.set_override(operator, "beta", str(alice.pk), None)
    assert services.is_enabled("beta", alice) is False


def test_set_override_refuses_unknown_targets(operator: Any) -> None:
    with pytest.raises(FlagNotFound):
        services.set_override(operator, "missing", "x", True)
    services.save_flag(operator, "beta", is_enabled=False)
    with pytest.raises(FlagNotFound):
        services.set_override(operator, "beta", "not-a-uuid", True)
