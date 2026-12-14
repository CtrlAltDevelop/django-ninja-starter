"""The shared Redis cache is off until a URL names one, and readiness then checks it."""

import importlib.util
import os
from pathlib import Path
from types import ModuleType
from unittest import mock

import pytest
from django.conf import settings
from django.test import Client, override_settings

SETTINGS = Path(__file__).resolve().parents[3] / "config" / "settings" / "base.py"
DEAD_REDIS = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": "redis://127.0.0.1:1/0",
    }
}


def load_settings(**environment: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location("_cache_probe_settings", SETTINGS)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, {"DJANGO_ENV_FILE": "", **environment}, clear=True):
        spec.loader.exec_module(module)
    return module


def test_cache_is_left_to_django_by_default() -> None:
    assert not hasattr(load_settings(), "CACHES")


def test_a_cache_url_configures_the_redis_cache() -> None:
    module = load_settings(DJANGO_CACHE_URL="redis://cache:6379/1")

    assert module.CACHES["default"]["BACKEND"] == DEAD_REDIS["default"]["BACKEND"]
    assert module.CACHES["default"]["LOCATION"] == "redis://cache:6379/1"


def test_readiness_does_not_check_an_unshared_cache(db: None) -> None:
    body = Client().get("/api/v1/health/ready").json()["data"]

    assert "cache" not in body["checks"]


def test_readiness_checks_a_configured_cache(db: None) -> None:
    with override_settings(CACHE_URL="redis://configured"):
        body = Client().get("/api/v1/health/ready").json()["data"]

    assert body["checks"]["cache"] == "ok"


@pytest.mark.parametrize("path", ["ready", "live"])
def test_probes_still_answer_when_the_cache_is_down(db: None, path: str) -> None:
    """A probe behind a rate limit kept in the dead cache would answer 500, not 503."""
    with override_settings(CACHE_URL="redis://127.0.0.1:1/0", CACHES=DEAD_REDIS):
        response = Client().get(f"/api/v1/health/{path}")

    assert response.status_code == (503 if path == "ready" else 200)
    assert settings.CACHES != DEAD_REDIS
