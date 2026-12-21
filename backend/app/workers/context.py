"""Shared state for one CPU task: database access, claim refresh, progress, cancellation."""

from __future__ import annotations

import shutil
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.base import utcnow
from app.db.models import Job
from app.domain.jobs import JobStatus, overall_progress
from app.storage.base import StorageBackend


class TaskAbortedError(Exception):
    """The job was cancelled, deleted, or claimed by someone else while the task ran."""


class PipelineError(Exception):
    """An expected processing failure with a user-readable message."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass
class TaskContext:
    settings: Settings
    storage: StorageBackend
    session_factory: sessionmaker[Session]
    job_id: uuid.UUID
    status: JobStatus
    claim_token: uuid.UUID
    _last_refresh: float = field(default=0.0)

    @property
    def scratch(self) -> Path:
        path = self.settings.scratch_root / self.job_id.hex / self.status.value
        path.mkdir(parents=True, exist_ok=True)
        return path

    def cleanup(self) -> None:
        shutil.rmtree(self.settings.scratch_root / self.job_id.hex / self.status.value, True)

    @contextmanager
    def session(self) -> Iterator[Session]:
        with self.session_factory() as db:
            yield db

    def load_job(self, db: Session) -> Job:
        """Load the job and check this task still owns it."""
        job = db.get(Job, self.job_id, populate_existing=True)
        if job is None or job.status != self.status or job.cpu_claim_token != self.claim_token:
            raise TaskAbortedError("job changed while processing")
        return job

    def progress(self, fraction: float, *, force: bool = False) -> None:
        """Report progress and keep the claim alive (at most once a second)."""
        now = time.monotonic()
        if not force and now - self._last_refresh < 1.0:
            return
        self._last_refresh = now
        with self.session() as db:
            job = self.load_job(db)
            job.progress = overall_progress(self.status, fraction)
            job.cpu_claim_expires_at = utcnow() + timedelta(seconds=self.settings.cpu_claim_seconds)
            db.commit()
