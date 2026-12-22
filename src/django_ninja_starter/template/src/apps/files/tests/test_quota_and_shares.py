"""The storage quota and expiring share links."""

from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.test import Client
from django.utils import timezone

from apps.files import services
from apps.files.models import FileShare
from apps.files.tests.conftest import PNG, bearer


def _upload(user: Any, content: bytes = PNG) -> str:
    made = services.upload(user, "a.png", ContentFile(content), len(content))
    return str(made["id"])


def test_an_upload_past_the_quota_is_refused(alice: Any, bob: Any, settings: Any) -> None:
    settings.FILES_QUOTA_MB = 1
    big = PNG + b"\x00" * (700 * 1024)
    _upload(alice, big)

    with pytest.raises(ValidationError):
        _upload(alice, big)

    _upload(bob, big)
    assert services.list_files(alice)["total"] == 1


def test_a_share_link_downloads_without_a_sign_in_until_it_dies(alice: Any) -> None:
    file_id = _upload(alice)
    client = Client()
    made = client.post(
        f"/api/v1/files/{file_id}/shares", {}, content_type="application/json", **bearer(alice)
    )
    assert made.status_code == 201, made.content
    link = urlsplit(made.json()["data"]["url"])
    url = f"{link.path}?{link.query}"

    assert made.json()["data"]["token"] not in FileShare.objects.get().token_hash
    download = client.get(url)
    assert download.status_code == 200
    assert b"".join(download.streaming_content) == PNG

    FileShare.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert client.get(url).status_code == 404


def test_only_the_owner_shares_and_revoking_ends_the_link(alice: Any, bob: Any, staff: Any) -> None:
    file_id = _upload(alice)
    for other in (bob, staff):
        with pytest.raises(services.FileNotFound):
            services.create_share(other, file_id)
        with pytest.raises(services.FileNotFound):
            services.revoke_shares(other, file_id)
    token = services.create_share(alice, file_id)["token"]

    assert services.revoke_shares(alice, file_id) == 1
    with pytest.raises(services.FileNotFound):
        services.open_shared(token)


def test_a_link_lifetime_is_bounded(alice: Any) -> None:
    with pytest.raises(ValidationError):
        services.create_share(alice, _upload(alice), services.MAX_SHARE_MINUTES + 1)
