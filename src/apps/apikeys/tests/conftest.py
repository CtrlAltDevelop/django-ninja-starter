"""Fixtures for the API key tests. Collection stops if the app is not installed."""

from typing import Any

import pytest
from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.test import RequestFactory

collect_ignore_glob = [] if django_apps.is_installed("apps.apikeys") else ["*"]


def access_token(user: Any) -> str:
    from infrastructure.auth.core.sessions import issue_credentials

    token: str = issue_credentials(RequestFactory().post("/"), user, method="password").access_token
    return token


@pytest.fixture(autouse=True)
def scopes(settings: Any) -> None:
    settings.API_KEY_SCOPES = ["reports:read", "reports:write"]


@pytest.fixture
def alice(db: None) -> Any:
    return get_user_model().objects.create_user(username="alice", email="alice@example.test")


@pytest.fixture
def bob(db: None) -> Any:
    return get_user_model().objects.create_user(username="bob", email="bob@example.test")
