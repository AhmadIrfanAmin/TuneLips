"""Upload endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile

from app.api.auth import CurrentUserId
from app.api.deps import DbSession, SettingsDep, StorageDep
from app.core.errors import openapi_error_responses
from app.schemas.jobs import MediaSummary
from app.services import jobs as jobs_service
from app.services import uploads as uploads_service

router = APIRouter(tags=["uploads"])


@router.post(
    "/uploads",
    status_code=201,
    summary="Upload a video or a song",
    responses=openapi_error_responses(401, 411, 413, 415, 422),
)
def upload(
    user_id: CurrentUserId,
    db: DbSession,
    storage: StorageDep,
    settings: SettingsDep,
    kind: Annotated[uploads_service.UploadKind, Form(description="`video` or `audio`")],
    file: Annotated[UploadFile, File(description="MP4/MOV video, or WAV/MP3/FLAC/M4A/AAC audio")],
) -> MediaSummary:
    """Checks the file type, contents and limits. The response has the file's duration."""
    media = uploads_service.store_upload(
        db,
        storage,
        settings,
        owner_id=user_id,
        kind=kind,
        filename=file.filename,
        stream=file.file,
    )
    summary = jobs_service.media_summary(media)
    if summary is None:  # an upload is always video or audio
        raise RuntimeError("unexpected media kind")
    return summary


@router.delete(
    "/uploads/{media_id}",
    status_code=204,
    summary="Delete an upload",
    responses=openapi_error_responses(401, 404, 409),
)
def delete_upload(
    media_id: uuid.UUID, user_id: CurrentUserId, db: DbSession, storage: StorageDep
) -> Response:
    uploads_service.delete_upload(db, storage, user_id, media_id)
    return Response(status_code=204)
