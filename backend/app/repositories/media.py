"""Queries for media files."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import Job, MediaFile
from app.domain.jobs import ACTIVE_STATUSES


def get_owned(db: Session, owner_id: uuid.UUID, media_id: uuid.UUID) -> MediaFile | None:
    media = db.get(MediaFile, media_id)
    if media is None or media.owner_id != owner_id:
        return None
    return media


def job_artifacts(db: Session, job_id: uuid.UUID, role: str | None = None) -> Sequence[MediaFile]:
    query = select(MediaFile).where(MediaFile.job_id == job_id)
    if role is not None:
        query = query.where(MediaFile.role == role)
    return db.scalars(query.order_by(MediaFile.created_at)).all()


def job_artifact(db: Session, job_id: uuid.UUID, role: str) -> MediaFile | None:
    items = job_artifacts(db, job_id, role)
    return items[-1] if items else None


def is_used_by_active_job(db: Session, media: MediaFile) -> bool:
    """True if an unfinished job still needs this file."""
    if media.job_id is not None:
        job = db.get(Job, media.job_id)
        if job is not None and job.status in ACTIVE_STATUSES:
            return True
    query = select(Job.id).where(
        Job.status.in_(ACTIVE_STATUSES),
        or_(Job.video_file_id == media.id, Job.audio_file_id == media.id),
    )
    return db.scalars(query.limit(1)).first() is not None


def used_by_other_jobs(db: Session, media_id: uuid.UUID, except_job: uuid.UUID) -> bool:
    query = select(Job.id).where(
        Job.id != except_job, or_(Job.video_file_id == media_id, Job.audio_file_id == media_id)
    )
    return db.scalars(query.limit(1)).first() is not None


def expired(db: Session, now: datetime, limit: int = 100) -> Sequence[MediaFile]:
    query = (
        select(MediaFile)
        .where(MediaFile.expires_at.is_not(None), MediaFile.expires_at < now)
        .order_by(MediaFile.expires_at)
        .limit(limit)
    )
    return db.scalars(query).all()
