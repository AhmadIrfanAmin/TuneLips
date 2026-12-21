"""The local CPU worker process.

Run: ``python -m app.workers.cpu`` (``make dev`` starts it for you).

It claims jobs waiting for CPU work (face detection, preparation, final rendering), runs
one step, and repeats. It also expires dead GPU leases and applies file retention.
Several CPU workers can run at once, because claims are atomic.
"""

from __future__ import annotations

import signal
import threading
import time
import uuid
from collections.abc import Callable
from types import FrameType

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger
from app.db.base import utcnow
from app.db.session import create_db_engine, create_session_factory
from app.domain.jobs import CPU_STATUSES, JobStatus
from app.media.ffmpeg import MediaProcessingError
from app.repositories import jobs as jobs_repo
from app.services import jobs as jobs_service
from app.services import maintenance
from app.storage.base import StorageBackend
from app.storage.local import LocalStorage
from app.workers.context import PipelineError, TaskAbortedError, TaskContext

logger = get_logger("app.workers.cpu")

Step = Callable[[TaskContext], None]
MAINTENANCE_INTERVAL_SECONDS = 30.0


class CpuWorker:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        storage: StorageBackend,
        steps: dict[JobStatus, Step] | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.storage = storage
        if steps is None:
            from app.workers.pipeline import STEPS  # imports OpenCV; only in the worker

            steps = dict(STEPS)
        self.steps = steps
        self.stop_event = threading.Event()
        self._last_maintenance = 0.0

    def run_forever(self) -> None:
        logger.info("cpu_worker_started")
        while not self.stop_event.is_set():
            worked = self.run_once()
            if not worked:
                self.stop_event.wait(self.settings.cpu_poll_seconds)
        logger.info("cpu_worker_stopped")

    def run_once(self) -> bool:
        """Do housekeeping if due, then process at most one job step. True if a step ran."""
        if time.monotonic() - self._last_maintenance >= MAINTENANCE_INTERVAL_SECONDS:
            self._maintenance()
        token = uuid.uuid4()
        with self.session_factory() as db:
            job = jobs_repo.claim_for_cpu(
                db, CPU_STATUSES, token, utcnow(), self.settings.cpu_claim_seconds
            )
            if job is None:
                return False
            job_id, status = job.id, job.status
        ctx = TaskContext(self.settings, self.storage, self.session_factory, job_id, status, token)
        self._run_step(ctx)
        return True

    def _maintenance(self) -> None:
        self._last_maintenance = time.monotonic()
        try:
            with self.session_factory() as db:
                maintenance.expire_leases(db, self.storage, utcnow())
                maintenance.apply_retention(db, self.storage, utcnow())
        except Exception:
            logger.exception("maintenance_failed")

    def _run_step(self, ctx: TaskContext) -> None:
        log = logger.bind(job_id=str(ctx.job_id), step=ctx.status.value)
        started = time.monotonic()
        log.info("step_started")
        try:
            self.steps[ctx.status](ctx)
            log.info("step_finished", seconds=round(time.monotonic() - started, 2))
        except TaskAbortedError:
            log.info("step_aborted")
        except PipelineError as exc:
            log.info("step_failed", code=exc.code)
            self._fail(ctx, exc.code, exc.message, exc.retryable)
        except MediaProcessingError:
            log.warning("step_media_error")
            self._fail(ctx, "processing_failed", "Video processing failed.", True)
        except Exception:
            log.exception("step_crashed")
            self._fail(ctx, "internal_error", "Processing failed unexpectedly.", True)
        finally:
            ctx.cleanup()

    def _fail(self, ctx: TaskContext, code: str, message: str, retryable: bool) -> None:
        try:
            with ctx.session() as db:
                job = ctx.load_job(db)
                # Only GPU work can be retried from the "failed" state: earlier steps need
                # a new job (the uploads may be the problem).
                can_retry = retryable and ctx.status == JobStatus.RECONSTRUCTING
                jobs_service.fail(db, job, code, message, retryable=can_retry)
                db.commit()
        except TaskAbortedError:
            pass


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    engine = create_db_engine(settings.database_url)
    worker = CpuWorker(
        settings, create_session_factory(engine), LocalStorage(settings.storage_root)
    )

    def _stop(signum: int, _frame: FrameType | None) -> None:
        logger.info("stop_requested", signal=signum)
        worker.stop_event.set()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    worker.run_forever()
    engine.dispose()


if __name__ == "__main__":
    main()
