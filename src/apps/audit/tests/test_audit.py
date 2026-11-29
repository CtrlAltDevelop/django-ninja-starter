"""The audit log: append-only, staff-read, same answer on every transport."""

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import grpc
import pytest
from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory
from django.utils import timezone

from apps.audit.grpc import audit_pb2, audit_pb2_grpc
from apps.audit.models import AuditEntry
from apps.audit.services import entries, record


def access_token(user: Any) -> str:
    from infrastructure.auth.core.sessions import issue_credentials

    return issue_credentials(RequestFactory().post("/"), user, method="password").access_token


@pytest.fixture
def alice(db: None) -> Any:
    return get_user_model().objects.create_user(username="alice", email="alice@example.test")


@pytest.fixture
def staff(db: None) -> Any:
    return get_user_model().objects.create_user(
        username="ops", email="ops@example.test", is_staff=True
    )


@pytest.fixture
def logged(alice: Any, staff: Any) -> list[AuditEntry]:
    request = RequestFactory().post("/", REMOTE_ADDR="203.0.113.7")
    return [
        record(alice, "update", staff, {"email": ["a", "b"]}, request=request),
        record(staff, "delete", alice),
    ]


def test_record_captures_target_actor_and_ip(logged: list[AuditEntry], alice: Any) -> None:
    entry = logged[0]

    assert entry.actor == alice
    assert entry.target_model == entry.actor._meta.label_lower
    assert entry.ip == "203.0.113.7"
    assert entry.changes == {"email": ["a", "b"]}


def test_entries_cannot_be_rewritten_or_deleted(logged: list[AuditEntry]) -> None:
    entry = logged[0]
    entry.action = "forged"

    with pytest.raises(PermissionError):
        entry.save()
    with pytest.raises(PermissionError):
        entry.delete()


def test_only_staff_read(logged: list[AuditEntry], alice: Any) -> None:
    from infrastructure.common.errors import ApiError

    with pytest.raises(ApiError) as refused:
        entries(alice)
    assert refused.value.status == 403


def test_filters_and_pagination(logged: list[AuditEntry], alice: Any, staff: Any) -> None:
    by_actor, count = entries(staff, actor_id=str(alice.pk))
    assert count == 1 and by_actor[0]["action"] == "update"

    by_target, _ = entries(staff, target_id=str(alice.pk))
    assert [row["action"] for row in by_target] == ["delete"]

    _, future = entries(staff, since=timezone.now() + timedelta(minutes=1))
    assert future == 0

    page, total = entries(staff, limit=1, offset=1)
    assert total == 2 and len(page) == 1


def test_rest_lists_for_staff_and_refuses_others(
    logged: list[AuditEntry], alice: Any, staff: Any
) -> None:
    client = Client()
    ok = client.get("/api/v1/audit/entries", HTTP_AUTHORIZATION=f"Bearer {access_token(staff)}")
    denied = client.get("/api/v1/audit/entries", HTTP_AUTHORIZATION=f"Bearer {access_token(alice)}")

    assert ok.status_code == 200
    assert ok.json()["data"]["count"] == 2
    assert denied.status_code == 403


def test_rest_has_no_write_route(logged: list[AuditEntry], staff: Any) -> None:
    response = Client().delete(
        f"/api/v1/audit/entries/{logged[0].id}",
        HTTP_AUTHORIZATION=f"Bearer {access_token(staff)}",
    )

    assert response.status_code in (404, 405)


def test_graphql_lists_for_staff(logged: list[AuditEntry], staff: Any) -> None:
    response = Client().post(
        "/graphql",
        json.dumps({"query": "{ auditEntries(limit: 1) { count entries { action ip } } }"}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {access_token(staff)}",
    )

    page = response.json()["data"]["auditEntries"]
    assert page["count"] == 2 and len(page["entries"]) == 1


def test_grpc_lists_for_staff_and_refuses_others(
    transactional_db: None, alice: Any, staff: Any, grpc_call: Callable[..., Any]
) -> None:
    record(alice, "update", staff, {"x": [1, 2]})
    stub = audit_pb2_grpc.AuditControllerStub

    reply = grpc_call(
        stub, "ListEntries", audit_pb2.ListEntriesRequest(), token=access_token(staff)
    )
    assert reply.count == 1 and reply.entries[0].action == "update"

    with pytest.raises(grpc.RpcError) as refused:
        grpc_call(stub, "ListEntries", audit_pb2.ListEntriesRequest(), token=access_token(alice))
    assert refused.value.code() == grpc.StatusCode.PERMISSION_DENIED
