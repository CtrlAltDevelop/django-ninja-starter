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


class FilePage(Schema):
    files: list[FileOut]
    total: int
    limit: int
    offset: int


class ShareIn(Schema):
    expires_in_minutes: int = 60


class ShareOut(Schema):
    """``url`` carries the token and is shown this once."""

    token: str
    url: str
    expires_at: datetime


class RevokedOut(Schema):
    revoked: int


class DeletedOut(Schema):
    id: UUID
    deleted: bool
