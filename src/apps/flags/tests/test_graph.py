import json
from typing import Any

import pytest
from django.test import Client

from apps.flags.models import Flag
from apps.flags.tests.conftest import bearer

pytestmark = pytest.mark.django_db

MY_FLAGS = "{ myFlags { key enabled } }"
FLAGS = "{ flags { key isEnabled rolloutPercentage overrides { userId isEnabled } } }"
SAVE = """
mutation($key: String!) {
  flagSave(key: $key, isEnabled: true, rolloutPercentage: 100) { key rolloutPercentage }
}
"""
OVERRIDE = """
mutation($key: String!, $userId: String!) {
  flagOverride(key: $key, userId: $userId, enabled: false) { overrides { userId isEnabled } }
}
"""
DELETE = "mutation($key: String!) { flagDelete(key: $key) }"


def graphql(query: str, user: Any = None, **variables: Any) -> dict[str, Any]:
    headers = bearer(user) if user else {}
    response = Client().post(
        "/graphql",
        json.dumps({"query": query, "variables": variables}),
        content_type="application/json",
        **headers,
    )
    return response.json()


def test_my_flags(alice: Any) -> None:
    Flag.objects.create(key="live", is_enabled=True)
    assert graphql(MY_FLAGS, alice)["data"]["myFlags"] == [{"key": "live", "enabled": True}]


def test_my_flags_needs_a_caller() -> None:
    body = graphql(MY_FLAGS)
    assert body["errors"][0]["extensions"]["status"] == 401


def test_members_are_refused_the_staff_fields(alice: Any) -> None:
    body = graphql(FLAGS, alice)
    assert body["errors"][0]["extensions"]["status"] == 403


def test_staff_round_trip(operator: Any, alice: Any) -> None:
    assert graphql(SAVE, operator, key="beta")["data"]["flagSave"] == {
        "key": "beta",
        "rolloutPercentage": 100,
    }
    overridden = graphql(OVERRIDE, operator, key="beta", userId=str(alice.pk))
    assert overridden["data"]["flagOverride"]["overrides"] == [
        {"userId": str(alice.pk), "isEnabled": False}
    ]
    assert graphql(MY_FLAGS, alice)["data"]["myFlags"] == [{"key": "beta", "enabled": False}]
    assert len(graphql(FLAGS, operator)["data"]["flags"]) == 1
    assert graphql(DELETE, operator, key="beta")["data"]["flagDelete"] is True
    assert not Flag.objects.exists()
