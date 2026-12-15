"""Data export and account deletion: the caller's own data, and only the caller's."""

import json
import re
from decimal import Decimal
from typing import Any

import pytest
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory

EXPORT = "/api/v1/users/me/export"
DELETE = "/api/v1/users/me/delete"
PASSWORD = "correct-horse-battery-staple"

pytestmark = pytest.mark.skipif(
    not apps.is_installed("infrastructure.auth.core"), reason="needs a login method"
)


def needs(app: str) -> Any:
    return pytest.mark.skipif(not apps.is_installed(f"apps.{app}"), reason=f"{app} is off")


def make_user(name: str, password: str | None = PASSWORD) -> Any:
    user = get_user_model().objects.create_user(
        username=name, email=f"{name}@example.test", password=password
    )
    user.profile.display_name = name.title()
    user.profile.bio = f"{name} bio"
    user.profile.save()
    return user


@pytest.fixture
def alice(db: None) -> Any:
    return make_user("alice")


@pytest.fixture
def bob(db: None) -> Any:
    return make_user("bob")


def bearer(user: Any) -> dict[str, str]:
    from infrastructure.auth.core.sessions import issue_credentials

    token = issue_credentials(RequestFactory().post("/"), user, method="password").access_token
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def post(path: str, body: dict[str, Any], headers: dict[str, str]) -> Any:
    return Client().post(path, body, content_type="application/json", **headers)


def test_export_and_deletion_need_a_credential(db: None) -> None:
    assert post(EXPORT, {"password": PASSWORD}, {}).status_code == 401
    assert post(DELETE, {"password": PASSWORD}, {}).status_code == 401


def test_export_is_the_callers_data_and_holds_no_secrets(alice: Any, bob: Any) -> None:
    headers = bearer(alice)

    response = post(EXPORT, {"password": PASSWORD}, headers)

    assert response.status_code == 200, response.content
    data = response.json()["data"]
    assert data["account"]["email"] == "alice@example.test"
    assert data["profile"]["bio"] == "alice bio"
    text = json.dumps(data)
    assert "bob" not in text
    for secret in (alice.password, "token_hash", "key_hash", "secret", "code_hash"):
        assert secret not in text


@pytest.mark.parametrize("password", ["", "wrong-password"])
def test_export_needs_the_password(alice: Any, password: str) -> None:
    response = post(EXPORT, {"password": password}, bearer(alice))

    assert response.status_code == 400, response.content
    assert "alice@example.test" not in response.content.decode()


def test_export_is_not_a_plain_get(alice: Any) -> None:
    assert Client().get(EXPORT, **bearer(alice)).status_code == 405


def test_export_asks_for_the_second_factor_too(alice: Any) -> None:
    from infrastructure.auth.twofactor.services import issue_recovery_codes

    codes = issue_recovery_codes(alice)
    headers = bearer(alice)
    proof = {"password": PASSWORD}

    assert post(EXPORT, proof, headers).status_code == 400
    proof |= {"second_factor": "recovery", "second_factor_code": codes[0]}
    assert post(EXPORT, proof, headers).status_code == 200


def test_a_passwordless_account_exports_with_an_emailed_code(db: None) -> None:
    from infrastructure.auth.core import delivery

    headers = bearer(make_user("carol", password=None))
    assert post(EXPORT, {}, headers).status_code == 400

    sent = post(f"{DELETE}/code", {}, headers).json()["data"]
    code = re.search(r"\d{4,}", delivery.outbox[-1].body)
    assert code
    response = post(EXPORT, {"ticket": sent["ticket"], "code": code[0]}, headers)

    assert response.status_code == 200, response.content


@pytest.mark.parametrize("password", ["", "wrong-password"])
def test_deletion_needs_the_password(alice: Any, password: str) -> None:
    response = post(DELETE, {"password": password}, bearer(alice))

    assert response.status_code == 400, response.content
    alice.refresh_from_db()
    assert alice.is_active and alice.email == "alice@example.test"


def test_deletion_anonymises_the_caller_and_nobody_else(alice: Any, bob: Any) -> None:
    from apps.audit.models import AuditEntry
    from apps.audit.services import record

    record(alice, "update", alice)
    headers = bearer(alice)

    response = post(DELETE, {"password": PASSWORD, "user_id": str(bob.pk)}, headers)

    assert response.status_code == 200, response.content
    alice.refresh_from_db()
    bob.refresh_from_db()
    assert alice.username.startswith("deleted-")
    assert alice.email is None and not alice.is_active and not alice.has_usable_password()
    assert alice.profile.display_name == "" and alice.profile.bio == ""
    assert AuditEntry.objects.filter(actor=alice).count() == 2
    assert post(EXPORT, {"password": PASSWORD}, headers).status_code == 401
    assert bob.is_active and bob.profile.bio == "bob bio"


def test_guesses_are_limited(alice: Any) -> None:
    headers = bearer(alice)

    codes = [post(DELETE, {"password": "nope"}, headers).status_code for _ in range(12)]

    assert codes[-1] == 429


def test_an_account_without_a_password_confirms_with_an_emailed_code(db: None) -> None:
    from infrastructure.auth.core import delivery

    carol = make_user("carol", password=None)
    headers = bearer(carol)
    assert post(DELETE, {}, headers).status_code == 400

    sent = post(f"{DELETE}/code", {}, headers).json()["data"]
    code = re.search(r"\d{4,}", delivery.outbox[-1].body)
    assert code
    response = post(DELETE, {"ticket": sent["ticket"], "code": code[0]}, headers)

    assert response.status_code == 200, response.content


def test_a_second_factor_is_asked_for_when_enrolled(alice: Any) -> None:
    from infrastructure.auth.twofactor.services import issue_recovery_codes

    codes = issue_recovery_codes(alice)
    headers = bearer(alice)

    assert post(DELETE, {"password": PASSWORD}, headers).status_code == 400
    wrong = {"password": PASSWORD, "second_factor": "recovery", "second_factor_code": "no"}
    assert post(DELETE, wrong, headers).status_code == 400
    right = {**wrong, "second_factor_code": codes[0]}
    assert post(DELETE, right, headers).status_code == 200


@needs("wallet")
def test_money_left_in_the_wallet_blocks_deletion(alice: Any) -> None:
    from apps.wallet.models import Wallet
    from apps.wallet.services import wallet_service

    wallet_service.adjust(
        alice, kind="bonus", amount=Decimal("5"), reference="gift", reason="welcome"
    )

    response = post(DELETE, {"password": PASSWORD}, bearer(alice))

    assert response.status_code == 409, response.content
    assert Wallet.objects.get(user=alice).entries.count() == 1
    alice.refresh_from_db()
    assert alice.is_active


@needs("wallet")
def test_an_emptied_wallet_is_closed_and_its_history_kept(alice: Any) -> None:
    from apps.wallet.models import Wallet
    from apps.wallet.services import wallet_service

    for kind, reference in (("bonus", "in"), ("adjustment_debit", "out")):
        wallet_service.adjust(
            alice, kind=kind, amount=Decimal("5"), reference=reference, reason="test"
        )

    assert post(DELETE, {"password": PASSWORD}, bearer(alice)).status_code == 200

    wallet = Wallet.objects.get(user=alice)
    assert wallet.status == "closed"
    assert wallet.entries.count() == 2


def order_for(user: Any, status: str) -> Any:
    from apps.shop.models import Order, ShippingMethod

    return Order.objects.create(
        user=user,
        shipping_method=ShippingMethod.objects.create(name=f"post-{status}", price=0),
        status=status,
        currency="USD",
        subtotal=10,
        total=10,
        note="leave at the back door",
        shipping_address={"full_name": "Alice", "line1": "1 Main St", "country": "GB"},
    )


@needs("shop")
def test_an_open_order_blocks_deletion(alice: Any) -> None:
    order_for(alice, "paid")

    assert post(DELETE, {"password": PASSWORD}, bearer(alice)).status_code == 409


@needs("shop")
def test_finished_orders_are_kept_without_the_address(alice: Any) -> None:
    from apps.shop.models import Address

    order = order_for(alice, "completed")
    order.shipping_method.delete()
    Address.objects.create(
        user=alice, full_name="Alice", phone="1", country="GB", city="x", postal_code="1", line1="1"
    )

    assert post(DELETE, {"password": PASSWORD}, bearer(alice)).status_code == 200

    order.refresh_from_db()
    assert order.total == 10
    assert order.shipping_address == {"country": "GB"} and order.note == ""
    assert not Address.objects.filter(user=alice).exists()


@needs("files")
def test_owned_files_are_removed(
    alice: Any,
    bob: Any,
    tmp_path: Any,
    settings: Any,
    django_capture_on_commit_callbacks: Any,
) -> None:
    from apps.files import services
    from apps.files.models import StoredFile

    settings.MEDIA_ROOT = tmp_path
    for owner in (alice, bob):
        upload = SimpleUploadedFile("a.txt", b"hello")
        services.upload(owner, "a.txt", upload, upload.size)

    with django_capture_on_commit_callbacks(execute=True):
        assert post(DELETE, {"password": PASSWORD}, bearer(alice)).status_code == 200

    assert [row.owner for row in StoredFile.objects.all()] == [bob]
    assert len([p for p in tmp_path.rglob("*") if p.is_file()]) == 1


def test_auth_events_are_kept_without_address_or_device(alice: Any) -> None:
    from infrastructure.auth.core.models import AuthEvent

    AuthEvent.objects.create(
        event_type="login_succeeded", user=alice, ip_address="203.0.113.1", user_agent="ua"
    )
    assert settings.AUTH_TOKEN_MODE != "none"

    assert post(DELETE, {"password": PASSWORD}, bearer(alice)).status_code == 200

    events = AuthEvent.objects.filter(user=alice)
    assert events.exists()
    assert not events.exclude(ip_address=None).exists()
    assert not events.exclude(user_agent="").exists()


@pytest.mark.parametrize(
    ("tight", "off"), [("LOGIN", "AUTH"), ("AUTH", "LOGIN")], ids=["per-user", "default"]
)
def test_deletion_endpoints_are_throttled_for_signed_in_callers(
    alice: Any, bob: Any, settings: Any, tight: str, off: str
) -> None:
    setattr(settings, f"API_THROTTLE_{tight}", "2/min")
    setattr(settings, f"API_THROTTLE_{off}", "")

    for path in (DELETE, f"{DELETE}/code", EXPORT):
        headers = bearer(alice)
        codes = [post(path, {}, headers).status_code for _ in range(3)]

        assert codes[-1] == 429, path
    assert post(DELETE, {}, bearer(bob)).status_code == 400


def test_guesses_are_limited_without_the_auth_apps(
    alice: Any, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from infrastructure.accounts import reauth

    settings.API_THROTTLE_LOGIN = settings.API_THROTTLE_AUTH = ""
    headers = bearer(alice)
    settings.AUTH_INSTALLED_APPS = []
    monkeypatch.setattr(reauth, "_auth_installed", lambda: False)

    codes = [post(DELETE, {"password": "nope"}, headers).status_code for _ in range(12)]

    assert codes[-1] == 429


@pytest.fixture
def social_only(db: None, settings: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """A passwordless account in a project with social login and no login method."""
    from infrastructure.accounts import reauth

    user = make_user("dora", password=None)
    headers = bearer(user)
    settings.AUTH_INSTALLED_APPS = []
    monkeypatch.setattr(reauth, "_auth_installed", lambda: False)
    return user, headers


def test_a_social_account_confirms_with_an_emailed_code(social_only: Any) -> None:
    from infrastructure.auth.core import delivery

    user, headers = social_only

    sent = post(f"{DELETE}/code", {}, headers).json()["data"]
    assert delivery.outbox[-1].destination == user.email
    code = re.search(r"\d{4,}", delivery.outbox[-1].body)
    assert code
    wrong = f"{(int(code[0]) + 1) % 10 ** len(code[0]):0{len(code[0])}d}"

    assert post(DELETE, {"ticket": sent["ticket"], "code": wrong}, headers).status_code == 400
    assert post(DELETE, {"ticket": "forged", "code": code[0]}, headers).status_code == 400
    assert post(DELETE, {"ticket": sent["ticket"], "code": code[0]}, headers).status_code == 200


def test_a_social_code_expires_and_is_bound_to_its_account(
    social_only: Any, settings: Any
) -> None:
    from infrastructure.auth.core import delivery

    _, headers = social_only
    sent = post(f"{DELETE}/code", {}, headers).json()["data"]
    code = re.search(r"\d{4,}", delivery.outbox[-1].body)
    assert code
    proof = {"ticket": sent["ticket"], "code": code[0]}

    assert post(DELETE, proof, bearer(make_user("eve", password=None))).status_code == 400
    settings.AUTH_CHALLENGE_TTL_SECONDS = -1
    assert post(DELETE, proof, headers).status_code == 400


def test_a_social_account_with_no_address_is_told_why(social_only: Any) -> None:
    user, headers = social_only
    user.email = None
    user.save(update_fields=["email"])

    response = post(f"{DELETE}/code", {}, headers)

    assert response.status_code == 409
    assert "administrator" in response.content.decode()


def test_social_codes_are_not_sent_without_limit(social_only: Any, settings: Any) -> None:
    settings.API_THROTTLE_LOGIN = settings.API_THROTTLE_AUTH = ""
    settings.AUTH_MAX_SENDS_PER_HOUR = 2
    _, headers = social_only

    codes = [post(f"{DELETE}/code", {}, headers).status_code for _ in range(3)]

    assert codes == [200, 200, 429]


@needs("support")
def test_uploads_of_deleted_tickets_go_and_other_records_stay(alice: Any, bob: Any) -> None:
    from apps.support.models import Attachment, Message, Ticket, Upload

    def attach(ticket: Any, owner: Any, name: str) -> None:
        message = Message.objects.create(ticket=ticket, author=owner, body="see file")
        upload = Upload.objects.create(owner=owner, name=name, url=f"/media/{name}")
        Attachment.objects.create(message=message, upload=upload, name=name, url=upload.url)

    mine = Ticket.objects.create(client=alice, subject="mine", reference="SUP-1")
    theirs = Ticket.objects.create(client=bob, subject="theirs", reference="SUP-2")
    attach(mine, alice, "alice-passport.png")
    attach(mine, bob, "reply-to-alice.png")
    attach(theirs, alice, "kept-record.png")
    attach(theirs, bob, "bobs-own.png")
    Upload.objects.create(owner=alice, name="staged.png", url="/media/staged.png")

    assert post(DELETE, {"password": PASSWORD}, bearer(alice)).status_code == 200

    assert sorted(Upload.objects.values_list("name", flat=True)) == [
        "bobs-own.png",
        "kept-record.png",
    ]
