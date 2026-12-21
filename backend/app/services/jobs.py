"""Job lifecycle: create, start, cancel, retry, delete, and status changes."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.model_catalog import MODEL_CATALOG
from app.db.base import utcnow
from app.db.models import ArtifactRole, FaceTrack, Job, JobEvent, MediaFile, MediaKind
from app.domain.jobs import TERMINAL_STATUSES, JobStatus, ensure_transition, overall_progress
from app.repositories import jobs as jobs_repo
from app.repositories import media as media_repo
from app.schemas.jobs import (
    FaceTrackOut,
    JobError,
    JobListItem,
    JobOut,
    JobOutput,
    JobPlan,
    MediaSummary,
)
from app.services import artifacts
from app.services.file_urls import user_media_url
from app.storage.base import StorageBackend

_FINAL = TERMINAL_STATUSES | {JobStatus.FAILED}
REQUIRED_FOR_GENERATION = (
    ArtifactRole.BASE_VIDEO,
    ArtifactRole.FACE_CROP_VIDEO,
    ArtifactRole.CROP_BOXES,
    ArtifactRole.CONDITIONING_AUDIO,
)


# --- status changes ----------------------------------------------------------------


def transition(
    db: Session,
    job: Job,
    target: JobStatus,
    *,
    event: str = "status_changed",
    data: dict[str, Any] | None = None,
    stage: str | None = None,
) -> None:
    """Change status (validated by the state machine) and record an event."""
    ensure_transition(job.status, target)
    previous = job.status
    job.status = target
    job.stage = stage or target.value
    job.progress = overall_progress(target)
    job.cpu_claim_token = None
    job.cpu_claim_expires_at = None
    if target in _FINAL:
        job.finished_at = utcnow()
    db.add(
        JobEvent(
            job_id=job.id,
            event_type=event,
            from_status=previous.value,
            to_status=target.value,
            data=data,
        )
    )


def fail(
    db: Session, job: Job, code: str, message: str, *, retryable: bool, event: str = "failed"
) -> None:
    """Move a job to ``failed`` with a user-readable reason."""
    job.error_code = code
    job.error_message = message[:500]
    job.error_retryable = retryable
    job.lease_worker_id = None
    job.lease_expires_at = None
    transition(db, job, JobStatus.FAILED, event=event, data={"code": code})


def cancel_now(db: Session, storage: StorageBackend, job: Job, *, reason: str) -> None:
    job.lease_worker_id = None
    job.lease_expires_at = None
    transition(db, job, JobStatus.CANCELLED, event="cancelled", data={"reason": reason})
    artifacts.delete_intermediates(db, storage, job)


# --- user actions ------------------------------------------------------------------


def _owned_job(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> Job:
    job = jobs_repo.get_owned(db, owner_id, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    return job


def _owned_upload(
    db: Session, owner_id: uuid.UUID, media_id: uuid.UUID, kind: MediaKind
) -> MediaFile:
    media = media_repo.get_owned(db, owner_id, media_id)
    if media is None or media.job_id is not None or media.kind != kind:
        raise NotFoundError(f"{kind.value.capitalize()} upload not found.")
    return media


def create_job(
    db: Session, settings: Settings, owner_id: uuid.UUID, video_id: uuid.UUID, audio_id: uuid.UUID
) -> Job:
    """Create a job from two uploads. Face detection starts in the background."""
    _owned_upload(db, owner_id, video_id, MediaKind.VIDEO)
    _owned_upload(db, owner_id, audio_id, MediaKind.AUDIO)
    job = Job(
        owner_id=owner_id,
        status=JobStatus.CREATED,
        model_name=settings.default_model,
        model_version=MODEL_CATALOG[settings.default_model].version,
        params={},
        video_file_id=video_id,
        audio_file_id=audio_id,
    )
    db.add(job)
    db.flush()
    db.add(JobEvent(job_id=job.id, event_type="created", to_status=JobStatus.CREATED.value))
    transition(db, job, JobStatus.VALIDATING)
    db.commit()
    return job


def get_job(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> Job:
    return _owned_job(db, owner_id, job_id)


def start_job(
    db: Session,
    settings: Settings,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    track_id: uuid.UUID,
    model_name: str | None,
) -> Job:
    """Confirm the face and model, then start preprocessing."""
    job = _owned_job(db, owner_id, job_id)
    if job.status != JobStatus.AWAITING_FACE_SELECTION:
        raise ConflictError("This job is not waiting for a face selection.")
    track = db.get(FaceTrack, track_id)
    if track is None or track.job_id != job.id:
        raise BadRequestError("That face does not belong to this job.", code="unknown_face")
    name = model_name or settings.default_model
    if name not in settings.enabled_models:
        raise BadRequestError(f"Model '{name}' is not available.", code="unknown_model")
    job.selected_track_id = track.id
    job.model_name = name
    job.model_version = MODEL_CATALOG[name].version
    job.params = {"seed": 0}
    transition(db, job, JobStatus.PREPROCESSING, data={"model": name, "track": track.track_index})
    db.commit()
    return job


def cancel_job(db: Session, storage: StorageBackend, owner_id: uuid.UUID, job_id: uuid.UUID) -> Job:
    job = _owned_job(db, owner_id, job_id)
    if job.status in _FINAL:
        raise ConflictError("This job has already finished.")
    if job.status == JobStatus.GENERATING:
        # The GPU worker learns about this at its next heartbeat and stops.
        job.cancel_requested = True
        db.add(JobEvent(job_id=job.id, event_type="cancel_requested"))
    else:
        cancel_now(db, storage, job, reason="user")
    db.commit()
    return job


def retry_job(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> Job:
    job = _owned_job(db, owner_id, job_id)
    if job.status != JobStatus.FAILED or not job.error_retryable:
        raise ConflictError("This job cannot be retried. Create a new job instead.")
    for role in REQUIRED_FOR_GENERATION:
        if media_repo.job_artifact(db, job.id, role.value) is None:
            raise ConflictError("The prepared files for this job have expired. Create a new job.")
    job.error_code = job.error_message = None
    job.error_retryable = False
    job.attempt = 0
    job.cancel_requested = False
    job.finished_at = None
    transition(db, job, JobStatus.QUEUED, event="retried", stage="waiting_for_gpu_worker")
    db.commit()
    return job


def delete_job(
    db: Session, storage: StorageBackend, owner_id: uuid.UUID, job_id: uuid.UUID
) -> None:
    """Delete a job, its files, and its uploads (unless another job uses them)."""
    job = _owned_job(db, owner_id, job_id)
    artifacts.delete_all_artifacts(db, storage, job)
    for media_id in (job.video_file_id, job.audio_file_id):
        if media_id and not media_repo.used_by_other_jobs(db, media_id, job.id):
            media = db.get(MediaFile, media_id)
            if media is not None:
                artifacts.delete_media(db, storage, media)
    db.delete(job)
    db.commit()


def complete(
    db: Session, storage: StorageBackend, settings: Settings, job: Job, output: MediaFile
) -> None:
    """Mark a job completed and set retention for its files."""
    now = utcnow()
    job.output_file_id = output.id
    output.expires_at = now + timedelta(hours=settings.output_retention_hours)
    for thumb in media_repo.job_artifacts(db, job.id, ArtifactRole.FACE_THUMBNAIL.value):
        thumb.expires_at = now + timedelta(hours=settings.output_retention_hours)
    for media_id in (job.video_file_id, job.audio_file_id):
        upload = db.get(MediaFile, media_id) if media_id else None
        if upload is not None:
            upload.expires_at = now + timedelta(hours=settings.upload_retention_hours)
    transition(db, job, JobStatus.COMPLETED, event="completed")
    artifacts.delete_intermediates(db, storage, job)


# --- responses ---------------------------------------------------------------------


def media_summary(media: MediaFile | None) -> MediaSummary | None:
    if media is None or media.kind not in (MediaKind.VIDEO, MediaKind.AUDIO):
        return None
    probe = media.probe or {}
    video = probe.get("video") or {}
    return MediaSummary(
        id=media.id,
        kind="video" if media.kind == MediaKind.VIDEO else "audio",
        original_filename=media.original_filename,
        size_bytes=media.size_bytes,
        duration_seconds=float(probe.get("duration_seconds") or 0.0),
        width=video.get("display_width"),
        height=video.get("display_height"),
        fps=video.get("fps"),
    )


def _track_out(settings: Settings, track: FaceTrack) -> FaceTrackOut:
    visible = sum(max(0.0, end - start) for start, end in track.segments)
    return FaceTrackOut(
        id=track.id,
        track_index=track.track_index,
        thumbnail_url=user_media_url(settings, track.thumbnail_file_id)
        if track.thumbnail_file_id
        else None,
        max_face_px=track.max_face_px,
        visible_seconds=round(visible, 1),
        quality_flags=list(track.quality_flags),
    )


def job_out(db: Session, settings: Settings, job: Job) -> JobOut:
    """Full job view for the API (signed URLs, no storage details)."""
    output = None
    if job.output_file_id:
        media = db.get(MediaFile, job.output_file_id)
        if media is not None:
            output = JobOutput(
                url=user_media_url(settings, media.id),
                download_url=user_media_url(settings, media.id, download=True),
                duration_seconds=(job.plan or {}).get("duration_seconds"),
                size_bytes=media.size_bytes,
            )
    plan = None
    if job.plan:
        plan = JobPlan.model_validate(
            {k: job.plan[k] for k in JobPlan.model_fields if k in job.plan}
        )
    error = None
    if job.status == JobStatus.FAILED and job.error_code:
        error = JobError(
            code=job.error_code,
            message=job.error_message or "The job failed.",
            retryable=job.error_retryable,
        )
    return JobOut(
        id=job.id,
        status=job.status.value,
        stage=job.stage,
        progress=job.progress,
        cancel_requested=job.cancel_requested,
        model_name=job.model_name,
        model_version=job.model_version,
        created_at=job.created_at,
        updated_at=job.updated_at,
        finished_at=job.finished_at,
        video=media_summary(db.get(MediaFile, job.video_file_id) if job.video_file_id else None),
        audio=media_summary(db.get(MediaFile, job.audio_file_id) if job.audio_file_id else None),
        faces=[_track_out(settings, t) for t in jobs_repo.face_tracks(db, job.id)],
        selected_track_id=job.selected_track_id,
        plan=plan,
        error=error,
        output=output,
    )


def job_list_item(db: Session, settings: Settings, job: Job) -> JobListItem:
    video = db.get(MediaFile, job.video_file_id) if job.video_file_id else None
    audio = db.get(MediaFile, job.audio_file_id) if job.audio_file_id else None
    thumb = None
    tracks = jobs_repo.face_tracks(db, job.id)
    chosen = next(
        (t for t in tracks if t.id == job.selected_track_id), tracks[0] if tracks else None
    )
    if chosen is not None and chosen.thumbnail_file_id:
        thumb = user_media_url(settings, chosen.thumbnail_file_id)
    return JobListItem(
        id=job.id,
        status=job.status.value,
        progress=job.progress,
        model_name=job.model_name,
        created_at=job.created_at,
        finished_at=job.finished_at,
        video_filename=video.original_filename if video else None,
        audio_filename=audio.original_filename if audio else None,
        thumbnail_url=thumb,
    )
