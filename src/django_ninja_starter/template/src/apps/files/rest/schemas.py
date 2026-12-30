"""The contract the file endpoints publish."""

from datetime import datetime
from uuid import UUID

from ninja import Schema


class FileOut(Schema):
    """One stored file's metadata. The bytes come from `/files/{id}/download`."""

    id: UUID
    owner_id: str
    name: str
    content_type: str
    size: int
    created_at: datetime
    sha256: str


class FilePage(Schema):
    files: list[FileOut]
    total: int
    limit: int
    offset: int


class FilePatch(Schema):
    name: str


class UsageOut(Schema):
    """``quota_bytes`` is 0 when there is no quota."""

    files: int
    bytes: int
    quota_bytes: int


class ShareIn(Schema):
    expires_in_minutes: int = 60
    max_downloads: int = 0


class ShareLinkOut(Schema):
    id: UUID
    expires_at: datetime
    created_at: datetime
    max_downloads: int
    downloads: int


class ShareOut(ShareLinkOut):
    """``url`` carries the token and is shown this once."""

    token: str
    url: str


class RevokedOut(Schema):
    revoked: int


class DeletedOut(Schema):
    id: UUID
    deleted: bool
