"""Periodic housekeeping: expired GPU leases and file retention."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.domain.jobs import JobStatus
from app.repositories import jobs as jobs_repo
from app.repositories import media as media_repo
from app.services import artifacts
from app.services import jobs as jobs_service
from app.storage.base import StorageBackend

logger = get_logger("app.maintenance")


def expire_leases(db: Session, storage: StorageBackend, now: datetime) -> int:
    """Re-queue (or fail) jobs whose GPU worker stopped sending heartbeats."""
    count = 0
    for job in jobs_repo.expired_leases(db, now):
        job.lease_worker_id = None
        job.lease_expires_at = None
        if job.cancel_requested:
            jobs_service.cancel_now(db, storage, job, reason="user")
        elif job.attempt < job.max_attempts:
            jobs_service.transition(
                db,
                job,
                JobStatus.QUEUED,
                event="lease_expired",
                data={"attempt": job.attempt},
                stage="waiting_for_gpu_worker",
            )
        else:
            jobs_service.fail(
                db,
                job,
                "worker_lost",
                "The GPU worker stopped responding several times. Try again later.",
                retryable=True,
            )
        count += 1
    db.commit()
    if count:
        logger.info("leases_expired", count=count)
    return count


def apply_retention(db: Session, storage: StorageBackend, now: datetime) -> int:
    """Delete expired files that no unfinished job needs."""
    deleted = 0
    for media in media_repo.expired(db, now):
        if media_repo.is_used_by_active_job(db, media):
            continue
        artifacts.delete_media(db, storage, media)
        deleted += 1
    db.commit()
    if deleted:
        logger.info("retention_deleted", count=deleted)
    return deleted
