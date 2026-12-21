"""Serve files to the browser through short-lived signed links (no bearer token)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app.api.deps import DbSession, SettingsDep, StorageDep
from app.core.errors import NotFoundError, openapi_error_responses
from app.db.models import MediaFile
from app.services import file_urls
from app.storage.base import StorageObjectNotFoundError

router = APIRouter(tags=["media"])


@router.get(
    "/media/{media_id}",
    summary="Download or stream a file (signed link)",
    response_class=FileResponse,
    responses=openapi_error_responses(403, 404),
)
def get_media(
    media_id: uuid.UUID,
    db: DbSession,
    storage: StorageDep,
    settings: SettingsDep,
    token: Annotated[str | None, Query()] = None,
) -> FileResponse:
    """Supports HTTP Range requests, so the browser can seek in videos."""
    payload = file_urls.check(settings, "user-media", token)
    if payload.get("m") != media_id.hex:
        raise NotFoundError("File not found.")
    media = db.get(MediaFile, media_id)
    if media is None:
        raise NotFoundError("File not found.")
    try:
        path = storage.local_path(media.storage_key)
    except StorageObjectNotFoundError:
        raise NotFoundError("File not found.") from None
    filename = None
    if payload.get("d"):
        suffix = media.storage_key.rsplit(".", 1)[-1]
        filename = f"tunelips-{(media.job_id or media.id).hex[:8]}.{suffix}"
    return FileResponse(
        path,
        media_type=media.content_type,
        filename=filename,
        content_disposition_type="attachment" if filename else "inline",
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
    )
