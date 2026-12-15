"""CORS and CSP do nothing until a deployment names what it allows."""

import asyncio
import importlib.util
import os
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import AsyncClient, Client

SETTINGS = Path(__file__).resolve().parents[3] / "config" / "settings" / "base.py"
LIVE = "/api/v1/health/live"
APP = "https://app.example.test"


def load_settings(**environment: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location("_cors_probe_settings", SETTINGS)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, {"DJANGO_ENV_FILE": "", **environment}, clear=True):
        spec.loader.exec_module(module)
    return module


def preflight(origin: str) -> Any:
    return Client().options(LIVE, HTTP_ORIGIN=origin, HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET")


def test_both_are_off_by_default() -> None:
    probe = load_settings()
    response = Client().get(LIVE, HTTP_ORIGIN=APP)

    assert probe.CORS_ALLOWED_ORIGINS == []
    assert probe.SECURE_CSP == {} and probe.SECURE_CSP_REPORT_ONLY == {}
    assert not any(name.lower().startswith("access-control") for name in response.headers)
    assert "Content-Security-Policy" not in response.headers


def test_a_listed_origin_may_read_the_answer(settings: Any) -> None:
    settings.CORS_ALLOWED_ORIGINS = [APP]

    response = Client().get(LIVE, HTTP_ORIGIN=APP)

    assert response["Access-Control-Allow-Origin"] == APP
    assert response["Access-Control-Expose-Headers"] == "X-Request-ID"
    assert "Origin" in response["Vary"]
    assert "Access-Control-Allow-Credentials" not in response


@pytest.mark.parametrize(
    "origin", ["https://evil.test", APP + ".evil.test", "http://app.example.test", "null", ""]
)
def test_any_other_origin_gets_nothing(settings: Any, origin: str) -> None:
    settings.CORS_ALLOWED_ORIGINS = [APP]

    for response in (Client().get(LIVE, HTTP_ORIGIN=origin), preflight(origin)):
        assert "Access-Control-Allow-Origin" not in response
        assert "Origin" in response["Vary"]


def test_a_preflight_is_answered(settings: Any) -> None:
    settings.CORS_ALLOWED_ORIGINS = [APP]
    settings.CORS_ALLOW_CREDENTIALS = True

    response = preflight(APP)

    assert response.status_code == 204
    assert response["Access-Control-Allow-Origin"] == APP
    assert response["Access-Control-Allow-Credentials"] == "true"
    assert "DELETE" in response["Access-Control-Allow-Methods"]
    assert "X-API-Key" in response["Access-Control-Allow-Headers"]


def test_the_async_path_answers_too(settings: Any) -> None:
    settings.CORS_ALLOWED_ORIGINS = [APP]

    async def get() -> Any:
        return await AsyncClient().get(LIVE, headers={"Origin": APP})

    assert asyncio.run(get())["Access-Control-Allow-Origin"] == APP


@pytest.mark.parametrize("bad", ["*", "app.example.test", APP + "/", APP + "/path"])
def test_a_loose_origin_is_refused_at_start_up(bad: str) -> None:
    with pytest.raises(ImproperlyConfigured, match="DJANGO_CORS_ALLOWED_ORIGINS"):
        load_settings(DJANGO_CORS_ALLOWED_ORIGINS=bad)


POLICY = "default-src 'self'; img-src 'self' data:; upgrade-insecure-requests;"


def test_a_policy_is_parsed_and_enforced(settings: Any) -> None:
    probe = load_settings(DJANGO_CSP_POLICY=POLICY)
    settings.SECURE_CSP = probe.SECURE_CSP

    header = Client().get(LIVE)["Content-Security-Policy"]

    assert header == "default-src 'self'; img-src 'self' data:; upgrade-insecure-requests"


def test_report_only_does_not_enforce() -> None:
    probe = load_settings(DJANGO_CSP_POLICY=POLICY, DJANGO_CSP_REPORT_ONLY="true")

    assert probe.SECURE_CSP == {}
    assert probe.SECURE_CSP_REPORT_ONLY["default-src"] == ["'self'"]
