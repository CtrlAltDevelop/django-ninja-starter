"""Hostile filter values."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model

from apps.audit import services
from infrastructure.common.errors import ApiError


@pytest.mark.parametrize("actor_id", ["abc", "1.5", "9" * 40])
def test_a_malformed_actor_id_is_a_refusal(db: None, actor_id: str) -> None:
    staff: Any = get_user_model().objects.create_user(username="s", is_staff=True)

    with pytest.raises(ApiError) as refused:
        services.entries(staff, actor_id=actor_id)

    assert refused.value.status == 400
