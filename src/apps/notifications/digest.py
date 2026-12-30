"""Mail each account that asked for it what it has not read yet."""

import logging
from datetime import timedelta

from django.core.mail import send_mail
from django.utils import timezone

from apps.notifications.models import Audience, Notification, NotificationPreference

logger = logging.getLogger(__name__)

#: How far back a first digest looks. Later ones start where the last one ended.
FIRST_WINDOW = timedelta(days=7)
#: Subjects written out in one mail; the rest are a number.
MAX_LINES = 20


def _mail(preference: NotificationPreference, count: int, subjects: list[str]) -> None:
    lines = [f"- {subject}" for subject in subjects]
    if count > len(subjects):
        lines.append(f"...and {count - len(subjects)} more.")
    noun = "notification" if count == 1 else "notifications"
    send_mail(f"You have {count} unread {noun}", "\n".join(lines), None, [preference.user.email])


def send_digests() -> tuple[int, int]:
    """Mail everybody due a digest. Returns how many were sent and how many failed.

    Each notification is mailed once: the time of the last digest is moved on
    before the mail goes out, so two runs at once cannot both send it, and put
    back if the mail server refuses.
    """
    sent = failed = 0
    due = (
        NotificationPreference.objects.select_related("user")
        .filter(email_digest=True, user__is_active=True)
        .exclude(user__email__isnull=True)
        .exclude(user__email="")
    )
    for preference in due.iterator():
        now, since = timezone.now(), preference.digest_sent_at
        unread = (
            Notification.objects.for_user(preference.user)
            .unread()
            .filter(
                audience=Audience.USER,
                created_at__gt=since or now - FIRST_WINDOW,
                created_at__lte=now,
            )
        )
        subjects = list(unread.values_list("subject", flat=True)[: MAX_LINES + 1])
        if not subjects:
            continue
        mine = NotificationPreference.objects.filter(pk=preference.pk, digest_sent_at=since)
        if not mine.update(digest_sent_at=now):
            continue  # Another run took it.
        try:
            _mail(preference, unread.count(), subjects[:MAX_LINES])
        except Exception:
            logger.exception("Could not mail the digest of account %s", preference.user_id)
            NotificationPreference.objects.filter(pk=preference.pk).update(digest_sent_at=since)
            failed += 1
        else:
            sent += 1
    return sent, failed
