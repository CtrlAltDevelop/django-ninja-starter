"""Fixtures for the flags tests. Collection stops when the app is not installed."""

from typing import Any

import pytest
from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import RequestFactory

FLAGS_INSTALLED = django_apps.is_installed("apps.flags")
collect_ignore_glob = [] if FLAGS_INSTALLED else ["*"]


def access_token(user: Any) -> str:
    from infrastructure.auth.core.sessions import issue_credentials

    request = RequestFactory().post("/")
    return issue_credentials(request, user, method="password").access_token


def bearer(user: Any) -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {access_token(user)}"}


@pytest.fixture(autouse=True)
def _empty_cache() -> None:
    cache.clear()


@pytest.fixture
def alice(db: None) -> Any:
    return get_user_model().objects.create_user(username="alice", email="alice@example.test")


@pytest.fixture
def operator(db: None) -> Any:
    return get_user_model().objects.create_user(
        username="operator", email="ops@example.test", is_staff=True
    )
