"""The files app's contribution to the project's GraphQL schema.

GraphQL has no binary type, so bytes travel base64-encoded both ways. The size
limit is checked against the encoded length before decoding, so an oversized
upload costs a rejection rather than the memory to decode it.
"""

import base64
import binascii
from typing import Any

import strawberry
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from strawberry.types import Info

from apps.files import services
from apps.files.graph.types import (
    FileContentType,
    FilePageType,
    FileShareLinkType,
    FileShareType,
    FileType,
    FileUsageType,
    file_type,
)
from infrastructure.common.errors import ApiError
from infrastructure.common.graph.errors import require_caller, resolver
from infrastructure.common.identity import caller
from infrastructure.common.responses import ResponseTitle


def _caller(info: Info[Any, Any]) -> Any:
    return require_caller(caller(info.context.request))


def _found(method: Any, *args: Any) -> Any:
    try:
        return method(*args)
    except services.FileNotFound as error:
        raise ApiError("No such file.", status=404, title=ResponseTitle.NOT_FOUND) from error
    except ValidationError as refused:
        raise ApiError("; ".join(refused.messages), status=400) from refused


def decode(content_base64: str) -> bytes:
    """Decode an upload, refusing one too large before spending memory on it."""
    limit = int(settings.FILES_MAX_UPLOAD_BYTES)
    if limit and len(content_base64) * 3 // 4 > limit + 2:
        raise ApiError(f"The limit is {limit // 1024} KB.", status=400)
    try:
        return base64.b64decode(content_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ApiError("contentBase64 is not valid base64.", status=400) from error


@strawberry.type
class Query:
    @strawberry.field(description="Files this account may see, newest first.")
    @resolver
    def files(
        self,
        info: Info[Any, Any],
        limit: int = services.DEFAULT_PAGE,
        offset: int = 0,
        search: str = "",
        content_type: str = "",
    ) -> FilePageType:
        page = services.list_files(
            _caller(info), limit=limit, offset=offset, search=search, content_type=content_type
        )
        return FilePageType(
            files=[file_type(row) for row in page["files"]],
            total=page["total"],
            limit=page["limit"],
            offset=page["offset"],
        )

    @strawberry.field(description="How much this account stores, and the most it may.")
    @resolver
    def file_usage(self, info: Info[Any, Any]) -> FileUsageType:
        held = services.usage(_caller(info))
        return FileUsageType(
            files=held["files"],
            total_bytes=str(held["bytes"]),
            quota_bytes=str(held["quota_bytes"]),
        )

    @strawberry.field(description="The live share links to one of your files.")
    @resolver
    def file_shares(self, info: Info[Any, Any], file_id: str) -> list[FileShareLinkType]:
        rows = _found(services.list_shares, _caller(info), file_id)
        return [FileShareLinkType(**row) for row in rows]

    @strawberry.field(description="One file's metadata.")
    @resolver
    def file(self, info: Info[Any, Any], file_id: str) -> FileType:
        return file_type(_found(services.get, _caller(info), file_id))

    @strawberry.field(description="One file's metadata and its bytes, base64-encoded.")
    @resolver
    def file_content(self, info: Info[Any, Any], file_id: str) -> FileContentType:
        meta, content = _found(services.read, _caller(info), file_id)
        return FileContentType(
            file=file_type(meta), content_base64=base64.b64encode(content).decode()
        )


@strawberry.type
class Mutation:
    @strawberry.mutation(description="Upload a file. The content is sniffed, not trusted.")
    @resolver
    def upload_file(self, info: Info[Any, Any], name: str, content_base64: str) -> FileType:
        user = _caller(info)
        content = decode(content_base64)
        try:
            return file_type(services.upload(user, name, ContentFile(content), len(content)))
        except ValidationError as refused:
            raise ApiError("; ".join(refused.messages), status=400) from refused

    @strawberry.mutation(description="Create an expiring share link for your own file.")
    @resolver
    def create_file_share(
        self,
        info: Info[Any, Any],
        file_id: str,
        expires_in_minutes: int = services.DEFAULT_SHARE_MINUTES,
        max_downloads: int = 0,
    ) -> FileShareType:
        made = _found(
            services.create_share, _caller(info), file_id, expires_in_minutes, max_downloads
        )
        return FileShareType(**made)

    @strawberry.mutation(description="End one share link to one of your files.")
    @resolver
    def revoke_file_share(self, info: Info[Any, Any], file_id: str, share_id: str) -> bool:
        _found(services.revoke_share, _caller(info), file_id, share_id)
        return True

    @strawberry.mutation(description="Rename one of your files.")
    @resolver
    def rename_file(self, info: Info[Any, Any], file_id: str, name: str) -> FileType:
        return file_type(_found(services.rename, _caller(info), file_id, name))

    @strawberry.mutation(description="End every share link to one of your files.")
    @resolver
    def revoke_file_shares(self, info: Info[Any, Any], file_id: str) -> int:
        return _found(services.revoke_shares, _caller(info), file_id)

    @strawberry.mutation(description="Delete one file.")
    @resolver
    def delete_file(self, info: Info[Any, Any], file_id: str) -> bool:
        _found(services.delete, _caller(info), file_id)
        return True
