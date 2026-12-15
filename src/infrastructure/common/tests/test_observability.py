"""Every response names its request, and the log lines can be asked for as JSON."""

import asyncio
import importlib.util
import json
import logging
import logging.config
import os
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import AsyncClient, Client

from infrastructure.common.observability import JsonFormatter, RequestIdFilter

SETTINGS = Path(__file__).resolve().parents[3] / "config" / "settings" / "base.py"
LIVE = "/api/v1/health/live"


def load_settings(**environment: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location("_log_probe_settings", SETTINGS)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, {"DJANGO_ENV_FILE": "", **environment}, clear=True):
        spec.loader.exec_module(module)
    return module


def test_every_response_carries_a_fresh_request_id() -> None:
    first = Client().get(LIVE)["X-Request-ID"]

    assert re.fullmatch(r"[0-9a-f]{32}", first)
    assert Client().get(LIVE)["X-Request-ID"] != first


def test_a_well_formed_incoming_id_is_kept() -> None:
    assert Client().get(LIVE, HTTP_X_REQUEST_ID="edge-42.a")["X-Request-ID"] == "edge-42.a"


@pytest.mark.parametrize("sent", ["a b", "x" * 65, "a\tb", '"}{'])
def test_a_hostile_incoming_id_is_replaced(sent: str) -> None:
    assert Client().get(LIVE, HTTP_X_REQUEST_ID=sent)["X-Request-ID"] != sent


def test_the_async_path_carries_it_too() -> None:
    async def get() -> Any:
        return await AsyncClient().get(LIVE, headers={"X-Request-ID": "async-1"})

    assert asyncio.run(get())["X-Request-ID"] == "async-1"


def test_the_request_line_is_logged_with_its_id(caplog: pytest.LogCaptureFixture) -> None:
    caplog.handler.addFilter(RequestIdFilter())
    with caplog.at_level(logging.INFO, logger="infrastructure.request"):
        Client().get(LIVE + "?token=hunter2", HTTP_X_REQUEST_ID="trace-7")

    [line] = [r for r in caplog.records if r.name == "infrastructure.request"]
    body = json.loads(JsonFormatter().format(line))
    assert body["request_id"] == "trace-7"
    assert (body["method"], body["path"], body["status"]) == ("GET", LIVE, 200)
    assert body["duration_ms"] >= 0
    assert "hunter2" not in json.dumps(body)


def test_json_keeps_the_traceback() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record = logging.LogRecord(
            "x", logging.ERROR, "f", 1, "failed %s", ("now",), sys.exc_info()
        )

    body = json.loads(JsonFormatter().format(record))

    assert body["message"] == "failed now"
    assert "RuntimeError: boom" in body["exception"]


def test_logging_is_left_to_django_by_default() -> None:
    assert not hasattr(load_settings(), "LOGGING")


@pytest.mark.parametrize("chosen", ["json", "text"])
def test_a_log_format_configures_a_working_handler(chosen: str) -> None:
    config = load_settings(DJANGO_LOG_FORMAT=chosen).LOGGING

    assert config["handlers"]["console"]["formatter"] == chosen
    logging.config.DictConfigurator(dict(config)).configure_formatter(config["formatters"][chosen])


def test_an_unknown_log_format_is_refused() -> None:
    with pytest.raises(ImproperlyConfigured, match="DJANGO_LOG_FORMAT"):
        load_settings(DJANGO_LOG_FORMAT="xml")


def text_formatter() -> logging.Formatter:
    config = load_settings(DJANGO_LOG_FORMAT="text").LOGGING
    configurator = logging.config.DictConfigurator(dict(config))
    formatter = configurator.configure_formatter(config["formatters"]["text"])
    assert isinstance(formatter, logging.Formatter)
    return formatter


@pytest.mark.parametrize("escape", ["%0A", "%0D", "%1B", "%C2%85", "%E2%80%A8"])
def test_a_path_cannot_break_or_forge_a_text_log_line(
    escape: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.handler.addFilter(RequestIdFilter())
    with caplog.at_level(logging.INFO, logger="infrastructure.request"):
        Client().get(f"/nope{escape}FORGED")

    [record] = [r for r in caplog.records if r.name == "infrastructure.request"]
    line = text_formatter().format(record)

    assert line.splitlines() == [line]
    assert "\x1b" not in line
    assert "FORGED" in line


def test_a_traceback_cannot_start_a_line_that_looks_like_a_record() -> None:
    try:
        raise RuntimeError("bad input\n2026-01-01 00:00:00 INFO forged\x1b[2K")
    except RuntimeError:
        record = logging.LogRecord("x", logging.ERROR, "f", 1, "failed", (), sys.exc_info())
    record.request_id = ""

    first, *rest = text_formatter().format(record).splitlines()

    assert first.endswith("failed")
    assert rest and all(line.startswith("  ") for line in rest)
    assert not any("\x1b" in line for line in rest)
