"""Renaming, searching, usage, checksums and share links one at a time."""

import hashlib
import json
from typing import Any
from unittest import mock

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import Client

from apps.files import services
from apps.files.models import FileShare, StoredFile
from apps.files.tests.conftest import PDF, PNG, bearer

BASE = "/api/v1/files"


def store(user: Any, name: str = "a.png", content: bytes = PNG) -> str:
    return str(services.upload(user, name, ContentFile(content), len(content))["id"])


def test_a_file_is_renamed_by_its_owner_only(alice: Any, bob: Any, staff: Any) -> None:
    made = store(alice)

    assert services.rename(alice, made, "../holiday photo.PNG")["name"] == "holiday photo.PNG"
    for other in (bob, staff):
        with pytest.raises(services.FileNotFound):
            services.rename(other, made, "mine.png")


@pytest.mark.parametrize("bad", ["", "photo.pdf", "photo", "a/", "x" * 300 + ".png", "\n"])
def test_a_name_that_does_not_fit_the_content_is_refused(alice: Any, bad: str) -> None:
    made = store(alice)
    with pytest.raises(ValidationError):
        services.rename(alice, made, bad)
    assert services.get(alice, made)["name"] == "a.png"


def test_control_characters_never_reach_a_name(alice: Any) -> None:
    """A NUL is refused by PostgreSQL and a newline by the download header: both were a 500."""
    made = store(alice, "a\x00b\r\nc.png")
    assert services.get(alice, made)["name"] == "abc.png"


def test_listing_narrows_by_name_and_kind(alice: Any, bob: Any) -> None:
    store(alice, "Invoice-1.pdf", PDF)
    store(alice, "photo.png")
    store(bob, "invoice-2.pdf", PDF)

    def names(**filters: Any) -> list[str]:
        return [row["name"] for row in services.list_files(alice, **filters)["files"]]

    assert names(search="invoice") == ["Invoice-1.pdf"]
    assert names(content_type="image/") == ["photo.png"]
    assert names(content_type="application/pdf") == ["Invoice-1.pdf"]
    assert names(content_type="image") == []
    assert services.list_files(alice, search="invoice")["total"] == 1


def test_usage_counts_your_own_files_even_for_staff(alice: Any, staff: Any, settings: Any) -> None:
    settings.FILES_QUOTA_MB = 1
    store(alice)
    store(staff, "s.pdf", PDF)

    expected = {"files": 1, "bytes": len(PDF), "quota_bytes": 1024 * 1024}
    assert services.usage(staff) == expected


def test_the_checksum_is_of_the_stored_bytes(alice: Any) -> None:
    made = store(alice)

    assert services.get(alice, made)["sha256"] == hashlib.sha256(PNG).hexdigest()
    assert services.read(alice, made)[1] == PNG


def test_a_link_stops_after_its_last_download(alice: Any) -> None:
    token = services.create_share(alice, store(alice), max_downloads=2)["token"]

    for _ in range(2):
        services.open_shared(token)[1].close()
    with pytest.raises(services.FileNotFound):
        services.open_shared(token)
    assert FileShare.objects.get().downloads == 2


def test_two_downloads_cannot_both_take_the_last_one(alice: Any) -> None:
    token = services.create_share(alice, store(alice), max_downloads=1)["token"]
    real = services._open

    def another_gets_there_first(row: StoredFile) -> Any:
        FileShare.objects.update(downloads=1)
        return real(row)

    with (
        mock.patch.object(services, "_open", another_gets_there_first),
        pytest.raises(services.FileNotFound),
    ):
        services.open_shared(token)


def test_links_are_listed_and_revoked_one_by_one(alice: Any, bob: Any) -> None:
    made = store(alice)
    keep, drop = (services.create_share(alice, made) for _ in range(2))
    spent = services.create_share(alice, made, max_downloads=1)
    services.open_shared(spent["token"])[1].close()

    listed = services.list_shares(alice, made)
    assert {row["id"] for row in listed} == {keep["id"], drop["id"]}
    assert all("token" not in row for row in listed)
    with pytest.raises(services.FileNotFound):
        services.revoke_share(bob, made, drop["id"])
    services.revoke_share(alice, made, drop["id"])
    with pytest.raises(services.FileNotFound):
        services.open_shared(drop["token"])
    services.open_shared(keep["token"])[1].close()
    with pytest.raises(services.FileNotFound):
        services.revoke_share(alice, made, "nonsense")


def test_bytes_missing_from_storage_answer_not_found(alice: Any) -> None:
    """A lifecycle rule or a restored database leaves a row with no bytes: it was a 500."""
    made = store(alice)
    default_storage.delete(StoredFile.objects.get().storage_key)

    assert Client().get(f"{BASE}/{made}/download", **bearer(alice)).status_code == 404


def test_over_rest(alice: Any) -> None:
    client = Client(**bearer(alice))
    made = store(alice)

    def send(method: str, path: str, body: Any = None) -> Any:
        return client.generic(method, f"{BASE}{path}", json.dumps(body), "application/json")

    assert send("PATCH", f"/{made}", {"name": "b.png"}).json()["data"]["name"] == "b.png"
    assert send("PATCH", f"/{made}", {"name": "b.exe"}).status_code == 400
    assert client.get(f"{BASE}/usage").json()["data"]["files"] == 1
    assert client.get(f"{BASE}?search=zzz").json()["data"]["total"] == 0
    assert send("POST", f"/{made}/shares", {"max_downloads": -1}).status_code == 400
    share = send("POST", f"/{made}/shares", {"max_downloads": 3}).json()["data"]
    assert client.get(f"{BASE}/{made}/shares").json()["data"][0]["max_downloads"] == 3
    assert send("DELETE", f"/{made}/shares/{share['id']}").json()["data"] == {"revoked": 1}
    assert send("DELETE", f"/{made}/shares/{share['id']}").status_code == 404
