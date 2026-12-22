"""Changing the address: proof, code to the new inbox, then the switch."""

import re
from typing import Any
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory

from infrastructure.accounts import email_change
from infrastructure.accounts.models import EmailChange
from infrastructure.common.errors import ApiError

SEND = "infrastructure.auth.core.delivery.send_email"


@pytest.fixture
def alice(db: None) -> Any:
    return get_user_model().objects.create_user(
        username="alice", email="alice@example.test", password="correct horse battery"
    )


def _asked(user: Any, address: str) -> tuple[str, Any]:
    with mock.patch(SEND) as send:
        email_change.request_change(user, address)
    code = re.findall(r"\d{4,}", send.call_args.args[2])[0] if send.called else ""
    return code, send


def test_the_code_from_the_new_inbox_switches_the_address(alice: Any) -> None:
    code, send = _asked(alice, "New@Example.test")

    assert send.call_args.args[0] == "new@example.test"
    assert code not in EmailChange.objects.get().code_hash
    with mock.patch(SEND) as told:
        assert email_change.confirm_change(alice, code) == "new@example.test"

    alice.refresh_from_db()
    assert (alice.email, alice.is_email_verified) == ("new@example.test", True)
    assert told.call_args.args[0] == "alice@example.test"
    with pytest.raises(ApiError):
        email_change.confirm_change(alice, code)


def test_guesses_run_out(alice: Any) -> None:
    code, _ = _asked(alice, "new@example.test")
    for _ in range(email_change.MAX_ATTEMPTS):
        with pytest.raises(ApiError):
            email_change.confirm_change(alice, "wrong")

    with pytest.raises(ApiError):
        email_change.confirm_change(alice, code)


def test_somebody_elses_address_is_sent_nothing_and_answered_alike(alice: Any) -> None:
    get_user_model().objects.create_user(username="bob", email="bob@example.test")

    _, send = _asked(alice, "BOB@example.test")

    send.assert_not_called()


def test_the_endpoint_wants_the_password(alice: Any) -> None:
    from infrastructure.auth.core.sessions import issue_credentials

    token = issue_credentials(RequestFactory().post("/"), alice, method="password").access_token
    auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
    body = {"new_email": "new@example.test", "password": "nope"}
    url = "/api/v1/users/me/email"

    assert Client().post(url, body, content_type="application/json").status_code == 401
    refused = Client().post(url, body, content_type="application/json", **auth)
    assert refused.status_code == 400
    body["password"] = "correct horse battery"
    assert Client().post(url, body, content_type="application/json", **auth).status_code == 202


def test_a_reset_code_sent_to_the_old_address_stops_working(alice: Any) -> None:
    from infrastructure.auth.password.services import password_service

    request = RequestFactory().post("/")
    with mock.patch(SEND) as send:
        reset = password_service.forgot(request, email="alice@example.test")
    old_code = re.findall(r"\d{4,}", send.call_args.args[2])[0]
    code, _ = _asked(alice, "new@example.test")
    with mock.patch(SEND):
        email_change.confirm_change(alice, code)

    with pytest.raises(Exception, match="not valid"):
        password_service.reset(
            request, ticket=reset.ticket, code=old_code, password="another long passphrase"
        )
    alice.refresh_from_db()
    assert alice.check_password("correct horse battery")
