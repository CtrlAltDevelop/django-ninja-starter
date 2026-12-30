from typing import Any

import pytest
from django.test import Client

from apps.flags.models import Flag, FlagOverride
from apps.flags.tests.conftest import bearer

pytestmark = pytest.mark.django_db
BASE = "/api/v1/flags"


def test_me_is_every_flag_evaluated_for_the_caller(alice: Any) -> None:
    beta = Flag.objects.create(key="beta", is_enabled=False)
    Flag.objects.create(key="live", is_enabled=True)
    FlagOverride.objects.create(flag=beta, user=alice, is_enabled=True)

    response = Client().get(f"{BASE}/me", **bearer(alice))

    assert response.status_code == 200, response.content
    assert response.json()["data"] == [
        {"key": "beta", "enabled": True, "variant": ""},
        {"key": "live", "enabled": True, "variant": ""},
    ]


def test_me_needs_a_credential() -> None:
    assert Client().get(f"{BASE}/me").status_code == 401


def test_a_member_cannot_manage_flags(alice: Any) -> None:
    client = Client()
    assert client.get(f"{BASE}/", **bearer(alice)).status_code == 403
    response = client.put(
        f"{BASE}/beta", {"is_enabled": True}, content_type="application/json", **bearer(alice)
    )
    assert response.status_code == 403
    assert not Flag.objects.exists()


def test_staff_manage_flags_end_to_end(operator: Any, alice: Any) -> None:
    client = Client()
    auth = bearer(operator)

    saved = client.put(
        f"{BASE}/beta",
        {"is_enabled": True, "rollout_percentage": 0, "description": "New thing"},
        content_type="application/json",
        **auth,
    )
    assert saved.status_code == 200, saved.content
    assert saved.json()["data"]["rollout_percentage"] == 0

    pinned = client.put(
        f"{BASE}/beta/overrides/{alice.pk}",
        {"enabled": True},
        content_type="application/json",
        **auth,
    )
    assert pinned.json()["data"]["overrides"] == [{"user_id": str(alice.pk), "is_enabled": True}]
    assert client.get(f"{BASE}/me", **bearer(alice)).json()["data"] == [
        {"key": "beta", "enabled": True, "variant": ""}
    ]

    assert [row["key"] for row in client.get(f"{BASE}/", **auth).json()["data"]] == ["beta"]
    assert client.get(f"{BASE}/beta", **auth).status_code == 200
    assert client.delete(f"{BASE}/beta", **auth).json()["data"] == {"deleted": True}
    assert client.get(f"{BASE}/beta", **auth).status_code == 404


def test_a_rollout_over_100_is_refused(operator: Any) -> None:
    response = Client().put(
        f"{BASE}/beta",
        {"is_enabled": True, "rollout_percentage": 150},
        content_type="application/json",
        **bearer(operator),
    )
    assert response.status_code in (400, 422)
