"""Job endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.auth import CurrentUserId
from app.api.deps import DbSession, SettingsDep, StorageDep
from app.core.errors import openapi_error_responses
from app.repositories import jobs as jobs_repo
from app.schemas.jobs import CreateJobRequest, JobListResponse, JobOut, StartJobRequest
from app.services import jobs as jobs_service

router = APIRouter(tags=["jobs"])
_ERRORS = openapi_error_responses(401, 404, 409)


@router.post("/jobs", status_code=201, summary="Create a job", responses=_ERRORS)
def create_job(
    body: CreateJobRequest, user_id: CurrentUserId, db: DbSession, settings: SettingsDep
) -> JobOut:
    """Starts face detection in the background. Poll the job until `awaiting_face_selection`."""
    job = jobs_service.create_job(db, settings, user_id, body.video_id, body.audio_id)
    return jobs_service.job_out(db, settings, job)


@router.get("/jobs", summary="Processing history", responses=openapi_error_responses(401))
def list_jobs(
    user_id: CurrentUserId,
    db: DbSession,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobListResponse:
    items, total = jobs_repo.list_owned(db, user_id, limit=limit, offset=offset)
    return JobListResponse(
        items=[jobs_service.job_list_item(db, settings, job) for job in items], total=total
    )


@router.get("/jobs/{job_id}", summary="Job status and results", responses=_ERRORS)
def get_job(
    job_id: uuid.UUID, user_id: CurrentUserId, db: DbSession, settings: SettingsDep
) -> JobOut:
    return jobs_service.job_out(db, settings, jobs_service.get_job(db, user_id, job_id))


@router.post("/jobs/{job_id}/start", summary="Choose the face and generate", responses=_ERRORS)
def start_job(
    job_id: uuid.UUID,
    body: StartJobRequest,
    user_id: CurrentUserId,
    db: DbSession,
    settings: SettingsDep,
) -> JobOut:
    job = jobs_service.start_job(db, settings, user_id, job_id, body.track_id, body.model_name)
    return jobs_service.job_out(db, settings, job)


@router.post("/jobs/{job_id}/cancel", summary="Cancel a job", responses=_ERRORS)
def cancel_job(
    job_id: uuid.UUID,
    user_id: CurrentUserId,
    db: DbSession,
    storage: StorageDep,
    settings: SettingsDep,
) -> JobOut:
    job = jobs_service.cancel_job(db, storage, user_id, job_id)
    return jobs_service.job_out(db, settings, job)


@router.post("/jobs/{job_id}/retry", summary="Retry a failed job", responses=_ERRORS)
def retry_job(
    job_id: uuid.UUID, user_id: CurrentUserId, db: DbSession, settings: SettingsDep
) -> JobOut:
    return jobs_service.job_out(db, settings, jobs_service.retry_job(db, user_id, job_id))


@router.delete(
    "/jobs/{job_id}", status_code=204, summary="Delete a job and its files", responses=_ERRORS
)
def delete_job(
    job_id: uuid.UUID, user_id: CurrentUserId, db: DbSession, storage: StorageDep
) -> Response:
    jobs_service.delete_job(db, storage, user_id, job_id)
    return Response(status_code=204)
