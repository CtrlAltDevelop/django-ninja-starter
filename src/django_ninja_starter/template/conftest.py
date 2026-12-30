"""Test-wide fixtures: isolation for global state, and a real gRPC server."""

from collections.abc import Callable, Iterator
from functools import cache as once
from typing import Any

import grpc
import pytest
from asgiref.sync import async_to_sync
from django.core.cache import cache

from infrastructure.auth.core import delivery
from infrastructure.auth.core.challenges import reset_challenge_store


@pytest.fixture(autouse=True)
def _isolate_auth_state() -> Iterator[None]:
    """Give every test an empty challenge store and an empty outbox.

    The in-memory store and the capturing delivery backends both live for the
    life of the process, so without this a ticket or a code from one test would
    still be sitting there during the next.
    """
    reset_challenge_store()
    delivery.outbox.clear()
    yield
    reset_challenge_store()
    delivery.outbox.clear()


@pytest.fixture(autouse=True)
def _empty_the_rate_limit_counters() -> Iterator[None]:
    """Give every test its own throttle budget.

    The rate-limit counters live in the default cache, which is per process and
    lives as long as the process does -- so without this the requests one test
    makes are still counted against the next one, and a suite that grows past a
    limit starts failing in whichever test happens to run last. That failure
    would point at the endpoint rather than at the counter, which is a bad
    afternoon.
    """
    cache.clear()
    yield
    cache.clear()


class _Registrations:
    """Stands in for a server and keeps what was registered against it."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def __getattr__(self, name: str) -> Callable[..., None]:
        return lambda *arguments: self.calls.append((name, arguments))


@once
def _registrations() -> list[tuple[str, tuple[Any, ...]]]:
    """The project's own handlers, built once: they are the same for every call."""
    from config.grpc import grpc_handlers

    server = _Registrations()
    grpc_handlers(server)
    return server.calls


@pytest.fixture
def grpc_call() -> Callable[..., Any]:
    """Call one RPC against a real server carrying this project's own handlers.

    Every gRPC test in this repository goes through here, so what they exercise
    is the generated stub and the registered servicer rather than a Python call
    dressed up as an RPC. The server is asyncio (see ``GRPC_FRAMEWORK``) and the
    tests around it are not, so each call gets its own loop, its own channel and
    a server that is stopped before it returns.

    ``async_to_sync`` rather than ``asyncio.run``: it sends the servicer's ORM
    work back to the test's own thread, and so to the test's own connection.
    ``db`` is therefore enough, and a test costs a rollback instead of a flush of
    every table. Only a test that needs ``on_commit`` wants ``transactional_db``.

    Pass ``token`` to send the credential the way a gRPC client does: as
    ``authorization`` metadata, which is where
    :func:`infrastructure.common.identity.grpc_caller` looks for it.
    """

    def call(stub_class: Any, method: str, request: Any, token: str | None = None) -> Any:
        async def run() -> Any:
            server = grpc.aio.server()
            port = server.add_insecure_port("127.0.0.1:0")
            for name, arguments in _registrations():
                getattr(server, name)(*arguments)
            await server.start()
            try:
                async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                    metadata = [("authorization", f"Bearer {token}")] if token else None
                    stub = stub_class(channel)
                    return await getattr(stub, method)(request, metadata=metadata)
            finally:
                await server.stop(None)

        return async_to_sync(run)()

    return call
