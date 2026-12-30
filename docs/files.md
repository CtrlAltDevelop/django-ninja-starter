# Files

Owned file uploads over REST, GraphQL and gRPC. Optional: naming it in
`DJANGO_FILES_ENABLED` installs its table, routes and admin; a project that does
not name it never imports the package. It lives in `src/apps/files`.

- **Storage** is Django's storage API. `DJANGO_STORAGE_BACKEND=filesystem` (the
  default) writes under `MEDIA_ROOT`; `DJANGO_STORAGE_BACKEND=s3` writes to a
  private bucket through django-storages (`pip install '.[s3]'`), configured by
  `DJANGO_AWS_STORAGE_BUCKET_NAME`, `DJANGO_AWS_S3_REGION_NAME`,
  `DJANGO_AWS_S3_ENDPOINT_URL`, `DJANGO_AWS_ACCESS_KEY_ID` and
  `DJANGO_AWS_SECRET_ACCESS_KEY`.
- **Validation**: a size limit (`DJANGO_FILES_MAX_UPLOAD_MB`) checked before the
  content is read, then the content type sniffed from the first bytes. The
  extension must be one the sniffed type is known by, so a renamed file is
  refused. Accepted: PNG, JPEG, GIF, WebP, PDF, zip (and Office documents),
  gzip, and plain text (`.txt .csv .json .md .log`). Nothing a browser executes.
- **Names**: stored under `<DJANGO_FILES_UPLOAD_PATH>/YYYY/MM/DD/<random>.<ext>`;
  the uploader's name is kept on the row and used only as the download filename.
- **Access**: the owner and staff may list, read, download and delete. Anybody
  else gets 404, the same as a missing id. Downloads are always attachments.
- **Finding**: `GET /files` takes `search` (part of the name) and `content_type`, exact or a
  family such as `image/`. `GET /files/usage` answers how many files and bytes the account holds
  and its quota.
- **Renaming**: `PATCH /files/{id}` by the owner; the extension must still fit the content.
- **Checksum**: `sha256` of the stored bytes is kept with the row, so a client can check a
  download or skip sending the same file again. Files stored by an older release have none.
- **Share links** can be limited with `max_downloads` as well as time. The owner lists the live
  ones and revokes them one by one or all together.
- Uploads share the `upload` rate-limit scope (`DJANGO_API_THROTTLE_UPLOAD`).

## Routes

<!-- generated:routes -->
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/files` | Bearer | List files this account may see |
| `POST` | `/api/v1/files` | Bearer | Upload a file |
| `GET` | `/api/v1/files/shared` | None | Download a file through a share link |
| `GET` | `/api/v1/files/usage` | Bearer | How much this account stores |
| `DELETE` | `/api/v1/files/{file_id}` | Bearer | Delete one file |
| `GET` | `/api/v1/files/{file_id}` | Bearer | Read one file's metadata |
| `PATCH` | `/api/v1/files/{file_id}` | Bearer | Rename a file |
| `GET` | `/api/v1/files/{file_id}/download` | Bearer | Download one file's bytes |
| `DELETE` | `/api/v1/files/{file_id}/shares` | Bearer | Revoke a file's share links |
| `GET` | `/api/v1/files/{file_id}/shares` | Bearer | List a file's live share links |
| `POST` | `/api/v1/files/{file_id}/shares` | Bearer | Create an expiring share link |
| `DELETE` | `/api/v1/files/{file_id}/shares/{share_id}` | Bearer | Revoke one share link |
<!-- /generated:routes -->

GraphQL: `files`, `file`, `fileContent` (base64), `uploadFile(name, contentBase64)`,
`deleteFile`, `renameFile`, `fileUsage`, `fileShares`, `revokeFileShare`. gRPC: `FileController`
with `List`, `Get`, `Upload`, `Download`, `Delete`, `Rename`, `Usage`, `Share`, `ListShares`,
`RevokeShare`, `RevokeShares`, the bytes as a protobuf `bytes` field.

## Models

<!-- generated:models -->
#### `FileShare`

One expiring link to a file. The token itself is never stored.

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | primary key, not editable |
| `file` | ForeignKey | → `files.StoredFile` |
| `token_hash` | Char | unique, not editable |
| `expires_at` | DateTime |  |
| `max_downloads` | PositiveInteger |  |
| `downloads` | PositiveInteger |  |
| `created_at` | DateTime | not editable |

#### `StoredFile`

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | primary key, not editable |
| `owner` | ForeignKey | → `accounts.User` |
| `name` | Char |  |
| `storage_key` | Char | unique, not editable |
| `content_type` | Char |  |
| `size` | PositiveBigInteger |  |
| `sha256` | Char |  |
| `created_at` | DateTime | not editable |
<!-- /generated:models -->

## Admin

<!-- generated:admin -->
| Model | Editable | Actions | Columns |
| --- | --- | --- | --- |
| `FileShare` | Yes | — | `file`, `expires_at`, `downloads`, `max_downloads`, `created_at` |
| `StoredFile` | Yes | — | `name`, `owner`, `content_type`, `size`, `created_at` |
<!-- /generated:admin -->

## Settings

<!-- generated:settings -->
| Environment variable | Required | Purpose |
| --- | --- | --- |
| `DJANGO_FILES_ENABLED` | **Yes** | whether this deployment carries file uploads at all. |
| `DJANGO_FILES_UPLOAD_PATH` | **Yes** | the folder or key prefix inside the configured storage files go under. |
| `DJANGO_FILES_MAX_UPLOAD_MB` | Optional | the largest file anybody may upload, in megabytes; zero means no limit. 0 or more. |
| `DJANGO_FILES_QUOTA_MB` | Optional | the most one account may have stored, in megabytes; zero means no quota. 0 or more. |
<!-- /generated:settings -->

## Quota and share links

`DJANGO_FILES_QUOTA_MB` (0 = none) caps what one account has stored.

`POST /files/{id}/shares` with `expires_in_minutes` (default 60, at most 7 days) answers a URL that
downloads the file without a sign-in; `DELETE /files/{id}/shares` revokes them all. Only the owner
can do either, and only a hash of the token is stored. The URL is the permission, so keep query
strings out of your proxy's access log.
