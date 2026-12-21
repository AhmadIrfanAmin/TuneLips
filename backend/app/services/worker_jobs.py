"""The GPU worker protocol (contract v1): lease, heartbeat, upload, complete, fail.

Workers pull work, so they can run anywhere that can reach this API (Colab, a GPU
server). A lease expires if heartbeats stop, and the job goes back to the queue.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.db.base import utcnow
from app.db.models import ArtifactRole, Job, JobEvent, MediaFile, Worker
from app.domain.jobs import JobStatus, ensure_transition, overall_progress
from app.repositories import jobs as jobs_repo
from app.repositories import media as media_repo
from app.services import artifacts
from app.services import jobs as jobs_service
from app.services.file_urls import worker_download_url, worker_upload_url
from app.storage.base import StorageBackend
from lipsync_contracts.worker_v1 import (
    AdapterRef,
    CompleteRequest,
    FailRequest,
    Heartbeat,
    HeartbeatResponse,
    InputFile,
    InputRole,
    JobSpec,
    LeaseRequest,
    OutputRole,
    OutputTarget,
    WorkerErrorCode,
)

_INPUTS = (
    (InputRole.FACE_CROP_VIDEO, ArtifactRole.FACE_CROP_VIDEO),
    (InputRole.CROP_BOXES, ArtifactRole.CROP_BOXES),
    (InputRole.CONDITIONING_AUDIO, ArtifactRole.CONDITIONING_AUDIO),
)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_worker(db: Session, name: str) -> tuple[Worker, str]:
    """Register a worker. Returns the plain token once; only its hash is stored."""
    token = "lsw_" + secrets.token_urlsafe(32)
    worker = Worker(name=name[:100], token_hash=hash_token(token))
    db.add(worker)
    db.commit()
    return worker, token


def authenticate(db: Session, token: str) -> Worker | None:
    worker = db.query(Worker).filter(Worker.token_hash == hash_token(token)).one_or_none()
    if worker is None or not worker.is_active:
        return None
    worker.last_seen_at = utcnow()
    db.commit()
    return worker


def _leased_job(db: Session, worker: Worker, job_id: uuid.UUID) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise NotFoundError("Job not found.", code="job_gone")
    if job.status != JobStatus.GENERATING or job.lease_worker_id != worker.id:
        raise ConflictError("This worker no longer holds the job's lease.", code="lease_lost")
    return job


def lease(
    db: Session,
    settings: Settings,
    worker: Worker,
    request: LeaseRequest,
    base_url: str | None = None,
) -> JobSpec | None:
    """Give the worker the oldest queued job it can run, or None."""
    supported = {(a.name, a.version) for a in request.capabilities.adapters}
    worker.capabilities = request.capabilities.model_dump(mode="json")
    now = utcnow()
    for job in jobs_repo.queued_for_models(db):
        if (job.model_name, job.model_version) not in supported:
            continue
        ensure_transition(job.status, JobStatus.GENERATING)
        expires = now + timedelta(seconds=settings.worker_lease_seconds)
        result = db.execute(
            update(Job)
            .where(Job.id == job.id, Job.status == JobStatus.QUEUED)
            .values(
                status=JobStatus.GENERATING,
                stage="generating",
                progress=overall_progress(JobStatus.GENERATING),
                lease_worker_id=worker.id,
                lease_expires_at=expires,
                attempt=Job.attempt + 1,
                started_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            continue  # another worker took it
        db.add(
            JobEvent(
                job_id=job.id,
                event_type="leased",
                from_status=JobStatus.QUEUED.value,
                to_status=JobStatus.GENERATING.value,
                data={"worker": worker.name, "gpu": request.capabilities.gpu_name},
            )
        )
        db.commit()
        db.refresh(job)
        return _job_spec(db, settings, job, worker, base_url)
    db.commit()
    return None


def _job_spec(
    db: Session, settings: Settings, job: Job, worker: Worker, base_url: str | None
) -> JobSpec:
    inputs = []
    for input_role, artifact_role in _INPUTS:
        media = media_repo.job_artifact(db, job.id, artifact_role.value)
        if media is None:
            raise ConflictError(f"Missing prepared input: {artifact_role.value}")
        inputs.append(
            InputFile(
                role=input_role,
                url=worker_download_url(settings, media.id, job.id, base_url),  # type: ignore[arg-type]
                sha256=media.sha256,
                size_bytes=media.size_bytes,
                content_type=media.content_type,
            )
        )
    output = OutputTarget(
        role=OutputRole.GENERATED_CROP_VIDEO,
        upload_url=worker_upload_url(  # type: ignore[arg-type]
            settings,
            job.id,
            worker.id,
            OutputRole.GENERATED_CROP_VIDEO.value,
            job.attempt,
            base_url,
        ),
        max_bytes=settings.max_generated_bytes,
        content_type="video/mp4",
    )
    if job.lease_expires_at is None or job.model_version is None:
        raise ConflictError("Job is not leased.", code="lease_lost")
    return JobSpec(
        job_id=job.id,
        attempt=job.attempt,
        lease_expires_at=job.lease_expires_at,
        heartbeat_interval_seconds=settings.worker_heartbeat_seconds,
        model=AdapterRef(name=job.model_name, version=job.model_version),
        params={k: v for k, v in job.params.items() if k != "seed"},
        seed=int(job.params.get("seed", 0)),
        inputs=inputs,
        outputs=[output],
    )


def heartbeat(
    db: Session, settings: Settings, worker: Worker, job_id: uuid.UUID, beat: Heartbeat
) -> HeartbeatResponse:
    job = _leased_job(db, worker, job_id)
    job.progress = overall_progress(JobStatus.GENERATING, beat.progress)
    job.stage = beat.stage
    job.lease_expires_at = utcnow() + timedelta(seconds=settings.worker_lease_seconds)
    db.commit()
    return HeartbeatResponse(cancel=job.cancel_requested, lease_expires_at=job.lease_expires_at)


def receive_output(
    db: Session,
    storage: StorageBackend,
    settings: Settings,
    payload: dict[str, object],
    job_id: uuid.UUID,
    source: Path,
) -> MediaFile:
    """Store an uploaded output after checking the signed upload grant still applies."""
    if payload.get("j") != job_id.hex or payload.get("r") != OutputRole.GENERATED_CROP_VIDEO.value:
        raise ConflictError("Upload link does not match this job.", code="invalid_file_link")
    job = db.get(Job, job_id)
    if job is None:
        raise NotFoundError("Job not found.", code="job_gone")
    if (
        job.status != JobStatus.GENERATING
        or job.lease_worker_id is None
        or job.lease_worker_id.hex != payload.get("w")
        or job.attempt != payload.get("a")
    ):
        raise ConflictError("This upload link belongs to an old lease.", code="lease_lost")
    media = artifacts.store_artifact(
        db,
        storage,
        settings,
        job,
        ArtifactRole.GENERATED_CROP_VIDEO,
        source,
        content_type="video/mp4",
        extension="mp4",
        max_bytes=settings.max_generated_bytes,
    )
    db.commit()
    return media


def complete(db: Session, worker: Worker, job_id: uuid.UUID, request: CompleteRequest) -> None:
    job = _leased_job(db, worker, job_id)
    uploaded = media_repo.job_artifact(db, job.id, ArtifactRole.GENERATED_CROP_VIDEO.value)
    claimed = request.outputs[0]
    if (
        uploaded is None
        or uploaded.sha256 != claimed.sha256
        or uploaded.size_bytes != claimed.size_bytes
    ):
        raise ConflictError(
            "The generated video was not uploaded correctly.", code="output_missing"
        )
    job.metrics = {"generation": request.metrics.model_dump(mode="json")}
    job.lease_worker_id = None
    job.lease_expires_at = None
    jobs_service.transition(db, job, JobStatus.RECONSTRUCTING, event="generated")
    db.commit()


def fail(
    db: Session, storage: StorageBackend, worker: Worker, job_id: uuid.UUID, request: FailRequest
) -> None:
    job = _leased_job(db, worker, job_id)
    if request.error_code == WorkerErrorCode.CANCELLED or job.cancel_requested:
        jobs_service.cancel_now(db, storage, job, reason="user")
    elif request.retryable and job.attempt < job.max_attempts:
        job.lease_worker_id = None
        job.lease_expires_at = None
        jobs_service.transition(
            db,
            job,
            JobStatus.QUEUED,
            event="retry_scheduled",
            data={"code": request.error_code.value, "attempt": job.attempt},
            stage="waiting_for_gpu_worker",
        )
    else:
        jobs_service.fail(
            db,
            job,
            request.error_code.value,
            _friendly_worker_error(request),
            retryable=request.retryable,
        )
    db.commit()


def _friendly_worker_error(request: FailRequest) -> str:
    messages = {
        WorkerErrorCode.GPU_OUT_OF_MEMORY: "The GPU ran out of memory. Try a shorter clip.",
        WorkerErrorCode.INPUT_INVALID: "The model could not use this video. Try a clearer face.",
        WorkerErrorCode.INPUT_DOWNLOAD_FAILED: "The GPU worker could not download the inputs.",
        WorkerErrorCode.OUTPUT_UPLOAD_FAILED: "The GPU worker could not upload the result.",
    }
    return messages.get(request.error_code, "The lip-sync model failed on this job.")
