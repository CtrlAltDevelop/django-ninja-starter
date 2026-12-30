"""Every decision the files app makes, for all three transports.

* **What may be stored.** A size limit checked before anything is read, then
  the content sniffed from its first bytes. The extension must be one the
  sniffed type is known by: a PNG named ``.pdf`` and an HTML page named ``.txt``
  are both refused, and nothing that is not on :data:`ALLOWED_TYPES` gets in.
* **Where it goes.** A random key under ``FILES_UPLOAD_PATH``, grouped by day.
  The uploader's name is kept on the row, never in the key.
* **Who may see it.** The owner, and staff. Anybody else gets the same "not
  found" a missing id gets, so an id never confirms another account's file.
"""

import hashlib
import logging
import posixpath
import uuid
from datetime import timedelta
from typing import IO, Any, cast
from uuid import UUID

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Count, F, Q, QuerySet, Sum
from django.utils import timezone

from apps.files.models import FileShare, StoredFile
from infrastructure.common.uploads import SNIFF_BYTES, check_size, extension_of, sniff
from infrastructure.oauth.core.tokens import generate_token, hash_token

logger = logging.getLogger(__name__)

DEFAULT_PAGE = 50
MAX_PAGE = 100
DEFAULT_SHARE_MINUTES = 60
MAX_SHARE_MINUTES = 7 * 24 * 60
MAX_SHARE_DOWNLOADS = 1_000_000

#: Sniffed type -> the extensions a file of that type may be named with. Office
#: documents are zip archives, so they sniff as one. Nothing a browser executes
#: is here: text is served as ``text/plain`` whatever it is named, and ``.html``,
#: ``.svg`` and ``.xml`` are not on any list.
ALLOWED_TYPES: dict[str, tuple[str, ...]] = {
    "image/png": (".png",),
    "image/jpeg": (".jpg", ".jpeg"),
    "image/gif": (".gif",),
    "image/webp": (".webp",),
    "application/pdf": (".pdf",),
    "application/zip": (".zip", ".docx", ".xlsx", ".pptx"),
    "application/gzip": (".gz",),
    "text/plain": (".txt", ".csv", ".json", ".md", ".log"),
}


class FileNotFound(LookupError):
    """No such file, or not one this account may see. Deliberately the same thing."""


def upload_root() -> str:
    return str(settings.FILES_UPLOAD_PATH).strip("/")


def window(limit: int, offset: int) -> tuple[int, int]:
    """Clamp a page request to something the database should be asked for."""
    return max(1, min(limit, MAX_PAGE)), max(0, offset)


def payload(row: StoredFile) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "owner_id": str(row.owner_id),
        "name": row.name,
        "content_type": row.content_type,
        "size": row.size,
        "created_at": row.created_at.isoformat(),
        "sha256": row.sha256,
    }


def share_payload(share: FileShare) -> dict[str, Any]:
    return {
        "id": str(share.id),
        "expires_at": share.expires_at.isoformat(),
        "created_at": share.created_at.isoformat(),
        "max_downloads": share.max_downloads,
        "downloads": share.downloads,
    }


def _visible(user: Any) -> QuerySet[StoredFile]:
    if user.is_staff:
        return StoredFile.objects.all()
    return StoredFile.objects.filter(owner=user)


def _row(user: Any, file_id: UUID | str) -> StoredFile:
    try:
        return _visible(user).get(pk=UUID(str(file_id)))
    except (StoredFile.DoesNotExist, ValueError):
        raise FileNotFound("No such file.") from None


def validate(name: str, content: IO[bytes], size: int) -> str:
    """Return the sniffed content type, or raise :class:`ValidationError`."""
    check_size(size, int(settings.FILES_MAX_UPLOAD_BYTES))
    content.seek(0)
    content_type = sniff(content.read(SNIFF_BYTES))
    content.seek(0)
    if content_type not in ALLOWED_TYPES:
        raise ValidationError("That kind of file is not accepted.")
    _check_extension(name, content_type)
    return content_type


def _check_extension(name: str, content_type: str) -> None:
    extension = extension_of(name)
    if extension not in ALLOWED_TYPES[content_type]:
        raise ValidationError(
            f"The content is {content_type}, which may be named "
            f"{', '.join(ALLOWED_TYPES[content_type])}, not {extension or 'with no extension'}."
        )


def _clean_name(name: str) -> str:
    """The last part of a path, without the control characters a header cannot carry."""
    last = posixpath.basename(name.replace("\\", "/"))
    return "".join(char for char in last if char.isprintable()).strip()


def _digest(content: IO[bytes]) -> str:
    content.seek(0)
    digest = hashlib.file_digest(cast(Any, content), "sha256").hexdigest()
    content.seek(0)
    return digest


def _used(user: Any) -> tuple[int, int]:
    held = StoredFile.objects.filter(owner=user).aggregate(count=Count("pk"), total=Sum("size"))
    return held["count"], held["total"] or 0


def _quota() -> int:
    return int(settings.FILES_QUOTA_MB) * 1024 * 1024


def usage(user: Any) -> dict[str, int]:
    """What this account stores, and the most it may. A quota of 0 is none."""
    count, total = _used(user)
    return {"files": count, "bytes": total, "quota_bytes": _quota()}


def _check_quota(user: Any, size: int) -> None:
    """Refuse an upload that would take ``user`` past the quota.

    The account row is locked first, so two uploads at once cannot both fit into
    the last of the space. Call inside a transaction.
    """
    limit = _quota()
    if not limit:
        return
    get_user_model().objects.select_for_update().filter(pk=user.pk).first()
    if _used(user)[1] + size > limit:
        raise ValidationError(f"That would exceed your storage quota of {limit // 1024} KB.")


def create_share(
    user: Any,
    file_id: UUID | str,
    expires_in_minutes: int = DEFAULT_SHARE_MINUTES,
    max_downloads: int = 0,
) -> dict[str, Any]:
    """A link anyone holding it can download from until it expires or is used up.

    Owner only, staff included. The token is answered here once; only its hash is kept.
    """
    if not 1 <= expires_in_minutes <= MAX_SHARE_MINUTES:
        raise ValidationError(f"A link lasts between 1 and {MAX_SHARE_MINUTES} minutes.")
    if not 0 <= max_downloads <= MAX_SHARE_DOWNLOADS:
        raise ValidationError(f"max_downloads is between 0 and {MAX_SHARE_DOWNLOADS}.")
    row = _owned_row(user, file_id)
    token = generate_token(32)
    expires_at = timezone.now() + timedelta(minutes=expires_in_minutes)
    share = FileShare.objects.create(
        file=row, token_hash=hash_token(token), expires_at=expires_at, max_downloads=max_downloads
    )
    return {"token": token, **share_payload(share)}


def _live_shares() -> QuerySet[FileShare]:
    """Links that still open something: not expired, and not used up."""
    return FileShare.objects.filter(expires_at__gt=timezone.now()).filter(
        Q(max_downloads=0) | Q(downloads__lt=F("max_downloads"))
    )


def list_shares(user: Any, file_id: UUID | str) -> list[dict[str, Any]]:
    """The live links to one of your files. A token is never shown again."""
    rows = _live_shares().filter(file=_owned_row(user, file_id)).order_by("-created_at")
    return [share_payload(share) for share in rows]


def revoke_share(user: Any, file_id: UUID | str, share_id: UUID | str) -> None:
    """End one link and leave the others."""
    try:
        wanted = UUID(str(share_id))
    except ValueError:
        raise FileNotFound("No such link.") from None
    deleted, _ = FileShare.objects.filter(file=_owned_row(user, file_id), pk=wanted).delete()
    if not deleted:
        raise FileNotFound("No such link.")


def revoke_shares(user: Any, file_id: UUID | str) -> int:
    """End every link to one of your files. Returns how many there were."""
    deleted, _ = FileShare.objects.filter(file=_owned_row(user, file_id)).delete()
    return deleted


def open_shared(token: str) -> tuple[dict[str, Any], IO[bytes]]:
    """The file a live link points at; unknown, expired, revoked and used up are one answer."""
    share = (
        _live_shares()
        .select_related("file")
        .filter(token_hash=hash_token(token), file__owner__is_active=True)
        .first()
    )
    if share is None:
        raise FileNotFound("No such file.")
    handle = _open(share.file)
    # Counted in one conditional update, so two downloads cannot both take the last one.
    if not _live_shares().filter(pk=share.pk).update(downloads=F("downloads") + 1):
        handle.close()
        raise FileNotFound("No such file.")
    return payload(share.file), handle


def _open(row: StoredFile) -> IO[bytes]:
    try:
        return default_storage.open(row.storage_key, "rb")
    except FileNotFoundError:
        logger.error("The bytes of file %s are missing from storage.", row.pk)
        raise FileNotFound("No such file.") from None


def _owned_row(user: Any, file_id: UUID | str) -> StoredFile:
    try:
        return StoredFile.objects.get(pk=UUID(str(file_id)), owner=user)
    except (StoredFile.DoesNotExist, ValueError):
        raise FileNotFound("No such file.") from None


def upload(user: Any, name: str, content: IO[bytes], size: int) -> dict[str, Any]:
    """Validate and store one file owned by ``user``."""
    content_type = validate(name, content, size)
    sha256 = _digest(content)
    key = posixpath.join(
        upload_root(), f"{timezone.now():%Y/%m/%d}", uuid.uuid4().hex + extension_of(name)
    )
    with transaction.atomic():
        _check_quota(user, size)
        stored = default_storage.save(key, content)
        try:
            row = StoredFile.objects.create(
                owner=user,
                name=_clean_name(name)[:255] or "file",
                storage_key=stored,
                content_type=content_type,
                size=size,
                sha256=sha256,
            )
        except Exception:
            default_storage.delete(stored)
            raise
    return payload(row)


def rename(user: Any, file_id: UUID | str, name: str) -> dict[str, Any]:
    """Give one of your files another name. Its extension still has to fit its content."""
    cleaned = _clean_name(name)
    if not cleaned or len(cleaned) > 255:
        raise ValidationError("A file name is between 1 and 255 characters.")
    row = _owned_row(user, file_id)
    _check_extension(cleaned, row.content_type)
    row.name = cleaned
    row.save(update_fields=["name"])
    return payload(row)


def list_files(
    user: Any,
    *,
    limit: int = DEFAULT_PAGE,
    offset: int = 0,
    search: str = "",
    content_type: str = "",
) -> dict[str, Any]:
    """A page of files. ``content_type`` is exact, or a family such as ``image/``."""
    limit, offset = window(limit, offset)
    rows = _visible(user)
    if search:
        rows = rows.filter(name__icontains=search)
    if content_type.endswith("/"):
        rows = rows.filter(content_type__startswith=content_type)
    elif content_type:
        rows = rows.filter(content_type=content_type)
    return {
        "files": [payload(row) for row in rows[offset : offset + limit]],
        "total": rows.count(),
        "limit": limit,
        "offset": offset,
    }


def get(user: Any, file_id: UUID | str) -> dict[str, Any]:
    return payload(_row(user, file_id))


def open_file(user: Any, file_id: UUID | str) -> tuple[dict[str, Any], IO[bytes]]:
    """The file's metadata and an open binary handle the caller must close."""
    row = _row(user, file_id)
    return payload(row), _open(row)


def read(user: Any, file_id: UUID | str) -> tuple[dict[str, Any], bytes]:
    meta, handle = open_file(user, file_id)
    with handle:
        return meta, handle.read()


def delete(user: Any, file_id: UUID | str) -> None:
    """Remove the row; its ``post_delete`` signal removes the bytes."""
    _row(user, file_id).delete()
