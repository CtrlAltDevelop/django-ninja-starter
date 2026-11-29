from typing import Any

import pytest
from django.test import Client

from apps.flags.models import Flag

pytestmark = pytest.mark.django_db


def test_staff_see_the_flag_admin(admin_user: Any) -> None:
    Flag.objects.create(key="beta")
    client = Client()
    client.force_login(admin_user)

    assert client.get("/admin/flags/flag/").status_code == 200
    assert client.get("/admin/flags/flag/add/").status_code == 200
