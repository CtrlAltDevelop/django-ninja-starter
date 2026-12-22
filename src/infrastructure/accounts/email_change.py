"""Changing the account's email address, proved from both sides.

The owner proves it is them, as for deletion (:mod:`.reauth`), and then proves the
new inbox is theirs with a code sent to it. Only a keyed digest of the code is
kept. Asking answers the same whether or not the address belongs to somebody
else, so the endpoint cannot be used to find accounts.
"""

from datetime import timedelta
from typing import Any

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from infrastructure.accounts.models import EmailChange
from infrastructure.common.errors import ApiError
from infrastructure.common.responses import ResponseTitle
from infrastructure.common.throttling import guard_rate

LIFETIME = timedelta(minutes=15)
MAX_ATTEMPTS = 5


def _digest(user: Any, new_email: str, code: str) -> str:
    value = f"{user.pk}:{new_email}:{code}"
    return salted_hmac("email_change", value, algorithm="sha256").hexdigest()


def _taken(user: Any, email: str) -> bool:
    others = get_user_model()._default_manager.exclude(pk=user.pk)
    return others.filter(email__iexact=email).exists()


def request_change(user: Any, new_email: str) -> None:
    """Email a code to ``new_email``. The caller has already verified the owner."""
    from infrastructure.auth.core.codes import generate_numeric_code
    from infrastructure.auth.core.delivery import send_email

    email = new_email.strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise ApiError("Enter a valid email address.") from None
    if len(email) > 254 or email == str(user.email or "").lower():
        raise ApiError("Enter an address other than your current one.")
    guard_rate(f"email-change:{user.pk}", settings.AUTH_MAX_SENDS_PER_HOUR, 3600)
    code = generate_numeric_code()
    EmailChange.objects.update_or_create(
        user=user,
        defaults={
            "new_email": email,
            "code_hash": _digest(user, email, code),
            "expires_at": timezone.now() + LIFETIME,
            "attempts": 0,
        },
    )
    if not _taken(user, email):
        subject = "Confirm your new email address"
        send_email(email, subject, f"{subject}: {code}")


def _invalid() -> ApiError:
    return ApiError("That code is not valid.", title=ResponseTitle.INVALID_CODE)


def confirm_change(user: Any, code: str) -> str:
    """Switch to the pending address and tell the old one. Returns the new address."""
    from infrastructure.auth.core.delivery import send_email

    # Counted before comparing, and committed on its own, so a wrong guess sticks.
    counted = EmailChange.objects.filter(
        user=user, expires_at__gt=timezone.now(), attempts__lt=MAX_ATTEMPTS
    ).update(attempts=F("attempts") + 1)
    pending = EmailChange.objects.filter(user=user).first()
    if not counted or pending is None:
        raise _invalid()
    if not constant_time_compare(pending.code_hash, _digest(user, pending.new_email, code)):
        raise _invalid()
    old = str(user.email or "")
    try:
        with transaction.atomic():
            # Deleting first makes the code single use under concurrent confirms.
            if not EmailChange.objects.filter(pk=pending.pk).delete()[0]:
                raise _invalid()
            if _taken(user, pending.new_email):
                raise IntegrityError
            user.email = pending.new_email
            user.email_verified_at = timezone.now()
            user.save(update_fields=["email", "email_verified_at", "updated_at"])
            if apps.is_installed("apps.audit"):
                from apps.audit.services import record

                record(user, "account.email_changed", user)
    except IntegrityError:
        user.email = old or None
        raise ApiError("That address cannot be used.", status=409) from None
    if old:
        send_email(
            old,
            "Your email address was changed",
            "The email address on your account was changed. If this was not you, contact support.",
        )
    return pending.new_email
