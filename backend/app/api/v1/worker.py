"""GPU worker API (contract v1). Requires a worker token, except signed file links."""

from __future__ import annotations

import re
import tempfile
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from app.api.auth import CurrentWorker
from app.api.deps import DbSession, SettingsDep, StorageDep
from app.core.errors import NotFoundError, PayloadTooLargeError, openapi_error_responses
from app.db.models import MediaFile
from app.services import file_urls, worker_jobs
from app.storage.base import StorageObjectNotFoundError
from lipsync_contracts.worker_v1 import (
    CompleteRequest,
    FailRequest,
    Heartbeat,
    HeartbeatResponse,
    JobSpec,
    LeaseRequest,
    UploadedOutput,
)

router = APIRouter(prefix="/worker", tags=["worker"])
_ERRORS = openapi_error_responses(401, 404, 409)
_VALID_HOST = re.compile(r"^[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?$")


@router.post(
    "/lease",
    summary="Ask for a job",
    response_model=JobSpec,
    responses={204: {"description": "No work available"}, **_ERRORS},
)
def lease(
    request: Request,
    body: LeaseRequest,
    worker: CurrentWorker,
    db: DbSession,
    settings: SettingsDep,
) -> Any:
    """File links in the job point back to the address the worker used to reach this API
    (for example a Cloudflare tunnel URL), unless ``LIPSYNC_WORKER_BASE_URL`` is set."""
    base_url = settings.worker_base_url or _request_base_url(request)
    spec = worker_jobs.lease(db, settings, worker, body, base_url)
    return spec if spec is not None else Response(status_code=204)


def _request_base_url(request: Request) -> str | None:
    """Base URL the worker used to reach us, e.g. a tunnel address.

    Tunnels terminate HTTPS and forward plain HTTP. If the tunnel says so
    (``X-Forwarded-Proto``) we use that. Otherwise any real domain name is assumed to be
    HTTPS, and only localhost, single-label hosts and IP addresses (a LAN GPU server) keep
    plain HTTP.
    """
    host = request.headers.get("host", "")
    if not _VALID_HOST.fullmatch(host):
        return None
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if forwarded in ("http", "https"):
        proto = forwarded
    else:
        name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        is_ip = name.replace(".", "").isdigit()
        local = name == "localhost" or "." not in name or is_ip
        proto = request.url.scheme if local else "https"
    return f"{proto}://{host}"


@router.post("/jobs/{job_id}/heartbeat", summary="Report progress", responses=_ERRORS)
def heartbeat(
    job_id: uuid.UUID, body: Heartbeat, worker: CurrentWorker, db: DbSession, settings: SettingsDep
) -> HeartbeatResponse:
    return worker_jobs.heartbeat(db, settings, worker, job_id, body)


@router.post(
    "/jobs/{job_id}/complete", status_code=204, summary="Report success", responses=_ERRORS
)
def complete(
    job_id: uuid.UUID, body: CompleteRequest, worker: CurrentWorker, db: DbSession
) -> Response:
    worker_jobs.complete(db, worker, job_id, body)
    return Response(status_code=204)


@router.post("/jobs/{job_id}/fail", status_code=204, summary="Report failure", responses=_ERRORS)
def fail(
    job_id: uuid.UUID,
    body: FailRequest,
    worker: CurrentWorker,
    db: DbSession,
    storage: StorageDep,
) -> Response:
    worker_jobs.fail(db, storage, worker, job_id, body)
    return Response(status_code=204)


@router.get(
    "/files/{media_id}",
    summary="Download a job input (signed link)",
    response_class=FileResponse,
    responses=openapi_error_responses(403, 404),
)
def download_input(
    media_id: uuid.UUID,
    db: DbSession,
    storage: StorageDep,
    settings: SettingsDep,
    token: Annotated[str | None, Query()] = None,
) -> FileResponse:
    payload = file_urls.check(settings, "worker-download", token)
    media = db.get(MediaFile, media_id)
    if payload.get("m") != media_id.hex or media is None or media.job_id is None:
        raise NotFoundError("File not found.")
    if payload.get("j") != media.job_id.hex:
        raise NotFoundError("File not found.")
    try:
        path = storage.local_path(media.storage_key)
    except StorageObjectNotFoundError:
        raise NotFoundError("File not found.") from None
    return FileResponse(path, media_type=media.content_type)


@router.put(
    "/uploads/{job_id}",
    summary="Upload the generated video (signed link)",
    responses=openapi_error_responses(403, 404, 409, 413),
)
async def upload_output(
    job_id: uuid.UUID,
    request: Request,
    db: DbSession,
    storage: StorageDep,
    settings: SettingsDep,
    token: Annotated[str | None, Query()] = None,
) -> UploadedOutput:
    """Raw request body (``video/mp4``). Streamed to a temp file, then stored."""
    payload = file_urls.check(settings, "worker-upload", token)
    settings.scratch_root.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=settings.scratch_root, suffix=".part") as handle:
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > settings.max_generated_bytes:
                raise PayloadTooLargeError("The generated video is too large.")
            handle.write(chunk)
        handle.flush()
        media = await run_in_threadpool(
            worker_jobs.receive_output, db, storage, settings, payload, job_id, Path(handle.name)
        )
    return UploadedOutput.model_validate(
        {"role": "generated_crop_video", "sha256": media.sha256, "size_bytes": media.size_bytes}
    )
