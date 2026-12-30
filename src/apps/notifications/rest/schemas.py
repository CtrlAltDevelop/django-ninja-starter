"""The contract the notification endpoints publish.

``read`` and ``dismissed`` are the fields worth pointing at: both are
per-account, and both are computed rather than stored on the row, because a
global notification is read and cleared away by each person separately. Two
clients signed in as different people can therefore be looking at the same
notification id with different values for either, and both are correct.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from ninja import Field, Schema

from apps.notifications.models import Audience, Level
from apps.notifications.services import MAX_PAGE


class NotificationOut(Schema):
    """One notification, as this account sees it."""

    id: UUID
    audience: Audience
    subject: str
    body: str
    level: Level
    link: str
    data: dict[str, Any] = {}
    created_at: datetime
    read: bool
    dismissed: bool
    expires_at: datetime | None = None


class NotificationPage(Schema):
    """A page of notifications, and how many there were to page through."""

    notifications: list[NotificationOut]
    total: int
    """Matching the same filters, ignoring ``limit`` and ``offset``."""

    limit: int
    offset: int


class UnreadCountOut(Schema):
    count: int


class ReadOut(Schema):
    """Confirmation, with the badge number a client would otherwise refetch for."""

    id: UUID
    unread: int
    changed: bool
    """False when it was already in that state. Success either way -- marking a
    read notification read is not an error, and a client that fired twice should
    not have to care which of the two arrived first."""


class ReadAllOut(Schema):
    count: int
    """How many changed. Zero means there was nothing to do."""

    unread: int


class ReadManyIn(Schema):
    ids: list[UUID] = Field(max_length=MAX_PAGE)


class PreferencesIn(Schema):
    """What is left out, or null, stays as it is."""

    muted_levels: list[str] | None = None
    email_digest: bool | None = None


class PreferencesOut(Schema):
    muted_levels: list[str]
    email_digest: bool
