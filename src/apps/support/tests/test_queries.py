"""The badge and the desk's breach count are computed by the database."""

from datetime import timedelta
from typing import Any

from django.utils import timezone

from apps.support.models import Ticket
from apps.support.services import SupportService


def test_breach_count_matches_the_model_property(db: None, django_user_model: Any) -> None:
    staff = django_user_model.objects.create_user(username="agent", is_staff=True)
    client = django_user_model.objects.create_user(username="client")
    now = timezone.now()
    past, future = now - timedelta(hours=1), now + timedelta(hours=1)
    cases: list[dict[str, Any]] = [
        {},
        {"first_response_due_at": past},
        {"first_response_due_at": future},
        {"first_response_due_at": past, "first_response_at": past - timedelta(hours=1)},
        {"first_response_due_at": past, "first_response_at": now},
        {"resolution_due_at": past},
        {"resolution_due_at": future},
    ]
    for number, fields in enumerate(cases):
        ticket = Ticket.objects.create(client=client, subject="s", reference=f"R{number}")
        Ticket.objects.filter(pk=ticket.pk).update(**fields)

    expected = sum(1 for ticket in Ticket.objects.live() if ticket.breached)

    assert SupportService().stats(staff)["breached"] == expected == 3
