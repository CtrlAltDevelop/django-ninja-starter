"""GraphQL types for stored files."""

from typing import Any

import strawberry


@strawberry.type
class FileType:
    id: str
    owner_id: str
    name: str
    content_type: str
    size: int
    created_at: str
    sha256: str


@strawberry.type
class FilePageType:
    files: list[FileType]
    total: int
    limit: int
    offset: int


@strawberry.type
class FileContentType:
    """A file and its bytes, base64-encoded because GraphQL has no binary scalar."""

    file: FileType
    content_base64: str


@strawberry.type
class FileShareType:
    """``token`` goes to ``GET /api/v1/files/shared?token=``. Shown this once."""

    token: str
    expires_at: str
    id: str
    created_at: str
    max_downloads: int
    downloads: int


@strawberry.type
class FileShareLinkType:
    """One live link. Its token was shown when it was made and is not kept."""

    id: str
    expires_at: str
    created_at: str
    max_downloads: int
    downloads: int


@strawberry.type
class FileUsageType:
    """Byte counts are text: a GraphQL ``Int`` stops at 2 GB. A quota of ``0`` is none."""

    files: int
    total_bytes: str
    quota_bytes: str


def file_type(row: dict[str, Any]) -> FileType:
    return FileType(**row)
