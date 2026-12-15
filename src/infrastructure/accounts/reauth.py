"""Proving again that the person holding a token is the person who owns the account.

Asked before an export and before anything irreversible. An account with a password gives it; one
without (code, magic-link and social signups) redeems a code sent to its own
address or number. An account with a second factor gives that too, so deleting
is never easier than signing in.

A project with social login only has no challenge store to hold that code, so
its ticket is a signed, expiring value carrying a keyed digest of the code.
"""

from dataclasses import dataclass
from typing import Any

from django.apps import apps
from django.conf import settings
from django.core import signing
from django.http import HttpRequest
from django.utils.crypto import constant_time_compare, salted_hmac

from infrastructure.common.errors import ApiError
from infrastructure.common.responses import ResponseTitle
from infrastructure.common.throttling import guard_rate

PURPOSE = "account_delete"
ATTEMPTS_PER_HOUR = 10
SENT_FACTORS = ("sms", "email")


@dataclass(frozen=True, slots=True)
class Proof:
    password: str = ""
    ticket: str = ""
    code: str = ""
    second_factor: str = ""
    second_factor_code: str = ""
    second_factor_ticket: str = ""


def _enrolled(user: Any) -> list[str]:
    if not apps.is_installed("infrastructure.auth.twofactor"):
        return []
    from infrastructure.auth.core.flows import enrolled_second_factors

    return enrolled_second_factors(user)


def _auth_installed() -> bool:
    return apps.is_installed("infrastructure.auth.core")


def _guard(user: Any) -> None:
    """Cap guesses per account, whichever address they come from."""
    if _auth_installed():
        from infrastructure.auth.core.throttling import guard_attempts

        guard_attempts(PURPOSE, str(user.pk), limit=ATTEMPTS_PER_HOUR)
    else:
        guard_rate(f"{PURPOSE}:{user.pk}", ATTEMPTS_PER_HOUR, 3600)


def _digest(user: Any, code: str) -> str:
    return salted_hmac(PURPOSE, f"{user.pk}:{code}", algorithm="sha256").hexdigest()


def _send_signed_code(user: Any) -> str:
    """Email a code and return its ticket, for a project with no challenge store."""
    from infrastructure.auth.core.codes import generate_numeric_code
    from infrastructure.auth.core.delivery import send_email

    email = str(user.email or "")
    if not email:
        raise ApiError(
            "This account has no email address to send a code to. Ask an administrator.",
            status=409,
        )
    guard_rate(f"{PURPOSE}:send:{user.pk}", settings.AUTH_MAX_SENDS_PER_HOUR, 3600)
    code = generate_numeric_code()
    subject = "Your account confirmation code"
    send_email(email, subject, f"{subject}: {code}")
    return signing.dumps([str(user.pk), _digest(user, code)], salt=PURPOSE)


def _check_signed_code(user: Any, ticket: str, code: str) -> None:
    try:
        subject, digest = signing.loads(
            ticket, salt=PURPOSE, max_age=settings.AUTH_CHALLENGE_TTL_SECONDS
        )
    except signing.BadSignature:
        subject, digest = "", ""
    if subject != str(user.pk) or not constant_time_compare(digest, _digest(user, code)):
        raise ApiError("That code is not valid.", title=ResponseTitle.INVALID_CODE)


def send_codes(request: HttpRequest, user: Any, *, second_factor: str = "") -> dict[str, str]:
    """Send whatever codes this account needs; returns the tickets that redeem them."""
    tickets = {"ticket": "", "second_factor_ticket": ""}
    if not _auth_installed():
        if not user.has_usable_password():
            tickets["ticket"] = _send_signed_code(user)
        return tickets
    if not user.has_usable_password():
        from infrastructure.auth.core.flows import send_code_challenge
        from infrastructure.auth.core.identities import account_email, account_phone

        email = account_email(user)
        destination = email or account_phone(user)
        if not destination:
            raise ApiError("This account has no address or number to send a code to.")
        tickets["ticket"] = send_code_challenge(
            request,
            purpose=PURPOSE,
            subject=str(user.pk),
            channel="email" if email else "sms",
            destination=destination,
            method=PURPOSE,
            intro="Your account confirmation code",
        )
    if second_factor in SENT_FACTORS and second_factor in _enrolled(user):
        from infrastructure.auth.twofactor.services import factor_for, send_factor_code

        tickets["second_factor_ticket"] = send_factor_code(user, factor_for(user, second_factor))[0]
    return tickets


def _check_first_factor(user: Any, proof: Proof) -> None:
    if user.has_usable_password():
        if not proof.password or not user.check_password(proof.password):
            raise ApiError(
                "That is not the current password for this account.",
                title=ResponseTitle.INCORRECT_PASSWORD,
            )
        return
    if not proof.ticket:
        raise ApiError("Request a code first, then send it back with its ticket.")
    if not _auth_installed():
        _check_signed_code(user, proof.ticket, proof.code)
        return
    from infrastructure.auth.core.challenges import get_challenge_store

    challenge = get_challenge_store().verify(proof.ticket, proof.code, purpose=PURPOSE)
    if challenge.subject != str(user.pk):
        raise ApiError("That code is not valid.", title=ResponseTitle.INVALID_CODE)


def _check_second_factor(user: Any, proof: Proof) -> None:
    enrolled = _enrolled(user)
    if not enrolled:
        return
    method = proof.second_factor
    if method not in enrolled:
        raise ApiError(f"Confirm with one of your second factors: {', '.join(enrolled)}.")
    from infrastructure.auth.twofactor import services

    if method == "totp":
        accepted = services.verify_totp(services.factor_for(user, method), proof.second_factor_code)
    elif method == "recovery":
        accepted = services.consume_recovery_code(user, proof.second_factor_code)
    else:
        challenge = services.redeem_factor_code(
            proof.second_factor_ticket, proof.second_factor_code, user
        )
        accepted = challenge.metadata.get("method") == method
    if not accepted:
        raise ApiError("That code is not valid.", title=ResponseTitle.INVALID_CODE)


def verify(user: Any, proof: Proof) -> None:
    """Raise unless ``proof`` shows the account's owner is the one asking."""
    _guard(user)
    _check_first_factor(user, proof)
    _check_second_factor(user, proof)
