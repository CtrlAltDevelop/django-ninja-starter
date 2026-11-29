"""``transactional_db`` throughout: the server answers on its own connection."""

from collections.abc import Callable
from typing import Any

import grpc
import pytest
from google.protobuf.empty_pb2 import Empty

from apps.flags.grpc import flags_pb2, flags_pb2_grpc
from apps.flags.models import Flag
from apps.flags.tests.conftest import access_token

Stub = flags_pb2_grpc.FlagControllerStub


def test_my_flags(transactional_db: None, alice: Any, grpc_call: Callable[..., Any]) -> None:
    Flag.objects.create(key="live", is_enabled=True)
    reply = grpc_call(Stub, "MyFlags", Empty(), token=access_token(alice))
    assert [(row.key, row.enabled) for row in reply.flags] == [("live", True)]


def test_members_cannot_save(
    transactional_db: None, alice: Any, grpc_call: Callable[..., Any]
) -> None:
    with pytest.raises(grpc.RpcError) as refused:
        grpc_call(
            Stub,
            "SaveFlag",
            flags_pb2.SaveFlagRequest(key="beta", is_enabled=True, rollout_percentage=-1),
            token=access_token(alice),
        )
    assert refused.value.code() == grpc.StatusCode.PERMISSION_DENIED


def test_staff_round_trip(
    transactional_db: None, operator: Any, alice: Any, grpc_call: Callable[..., Any]
) -> None:
    token = access_token(operator)
    saved = grpc_call(
        Stub,
        "SaveFlag",
        flags_pb2.SaveFlagRequest(key="beta", is_enabled=False, rollout_percentage=-1),
        token=token,
    )
    assert saved.flag.rollout_percentage == -1
    assert Flag.objects.get(key="beta").rollout_percentage is None

    pinned = grpc_call(
        Stub,
        "SetOverride",
        flags_pb2.SetOverrideRequest(key="beta", user_id=str(alice.pk), enabled=True),
        token=token,
    )
    assert [o.user_id for o in pinned.flag.overrides] == [str(alice.pk)]
    cleared = grpc_call(
        Stub,
        "SetOverride",
        flags_pb2.SetOverrideRequest(key="beta", user_id=str(alice.pk), clear=True),
        token=token,
    )
    assert list(cleared.flag.overrides) == []

    assert [row.key for row in grpc_call(Stub, "ListFlags", Empty(), token=token).flags] == ["beta"]
    assert grpc_call(
        Stub, "DeleteFlag", flags_pb2.DeleteFlagRequest(key="beta"), token=token
    ).deleted
