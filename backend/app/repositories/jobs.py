"""Queries for jobs, including atomic claims used by workers."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.db.models import FaceTrack, Job
from app.domain.jobs import JobStatus


def get_owned(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> Job | None:
    job = db.get(Job, job_id)
    if job is None or job.owner_id != owner_id:
        return None
    return job


def list_owned(
    db: Session, owner_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[Sequence[Job], int]:
    base = select(Job).where(Job.owner_id == owner_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = db.scalars(base.order_by(Job.created_at.desc()).limit(limit).offset(offset)).all()
    return items, int(total)


def face_tracks(db: Session, job_id: uuid.UUID) -> Sequence[FaceTrack]:
    query = select(FaceTrack).where(FaceTrack.job_id == job_id).order_by(FaceTrack.track_index)
    return db.scalars(query).all()


def claim_for_cpu(
    db: Session,
    statuses: Iterable[JobStatus],
    token: uuid.UUID,
    now: datetime,
    ttl_seconds: int,
) -> Job | None:
    """Atomically claim the oldest job waiting for CPU work. Safe with several workers."""
    status_list = list(statuses)
    unclaimed = or_(Job.cpu_claim_expires_at.is_(None), Job.cpu_claim_expires_at < now)
    candidates = db.execute(
        select(Job.id, Job.status)
        .where(Job.status.in_(status_list), unclaimed)
        .order_by(Job.updated_at)
        .limit(5)
    ).all()
    for job_id, status in candidates:
        result = db.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == status, unclaimed)
            .values(
                cpu_claim_token=token, cpu_claim_expires_at=now + timedelta(seconds=ttl_seconds)
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 1:  # type: ignore[attr-defined]
            db.commit()
            return db.get(Job, job_id, populate_existing=True)
    db.rollback()
    return None


def queued_for_models(db: Session, limit: int = 20) -> Sequence[Job]:
    query = (
        select(Job)
        .where(Job.status == JobStatus.QUEUED, Job.cancel_requested.is_(False))
        .order_by(Job.updated_at)
        .limit(limit)
    )
    return db.scalars(query).all()


def expired_leases(db: Session, now: datetime) -> Sequence[Job]:
    query = select(Job).where(
        Job.status == JobStatus.GENERATING,
        Job.lease_expires_at.is_not(None),
        Job.lease_expires_at < now,
    )
    return db.scalars(query).all()
