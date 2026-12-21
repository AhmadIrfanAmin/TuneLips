"""Job lifecycle: the statuses and the only transitions allowed between them.

    created -> validating -> awaiting_face_selection -> preprocessing -> queued
            -> generating -> reconstructing -> completed

Any non-final status can move to ``failed`` or ``cancelled``. ``generating -> queued``
re-queues a job whose worker lease expired. ``failed -> queued`` is a user retry. The
service layer decides whether a failure can be retried.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from app.core.errors import ConflictError


class JobStatus(StrEnum):
    """Every status a job can be in."""

    CREATED = "created"
    VALIDATING = "validating"
    AWAITING_FACE_SELECTION = "awaiting_face_selection"
    PREPROCESSING = "preprocessing"
    QUEUED = "queued"
    GENERATING = "generating"
    RECONSTRUCTING = "reconstructing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = frozenset({JobStatus.COMPLETED, JobStatus.CANCELLED})
_END = frozenset({JobStatus.FAILED, JobStatus.CANCELLED})

ALLOWED_TRANSITIONS: Mapping[JobStatus, frozenset[JobStatus]] = MappingProxyType(
    {
        JobStatus.CREATED: frozenset({JobStatus.VALIDATING}) | _END,
        JobStatus.VALIDATING: frozenset({JobStatus.AWAITING_FACE_SELECTION}) | _END,
        JobStatus.AWAITING_FACE_SELECTION: frozenset({JobStatus.PREPROCESSING}) | _END,
        JobStatus.PREPROCESSING: frozenset({JobStatus.QUEUED}) | _END,
        JobStatus.QUEUED: frozenset({JobStatus.GENERATING}) | _END,
        JobStatus.GENERATING: frozenset({JobStatus.RECONSTRUCTING, JobStatus.QUEUED}) | _END,
        JobStatus.RECONSTRUCTING: frozenset({JobStatus.COMPLETED}) | _END,
        JobStatus.FAILED: frozenset({JobStatus.QUEUED}),
        JobStatus.COMPLETED: frozenset(),
        JobStatus.CANCELLED: frozenset(),
    }
)


class InvalidJobTransitionError(ConflictError):
    """The requested status change is not allowed from the current status."""

    code = "invalid_job_transition"
    title = "Invalid job status change"


ACTIVE_STATUSES = frozenset(JobStatus) - TERMINAL_STATUSES - {JobStatus.FAILED}
CPU_STATUSES = (JobStatus.VALIDATING, JobStatus.PREPROCESSING, JobStatus.RECONSTRUCTING)

# Share of overall progress covered by each status: (start, end).
_PROGRESS_SPAN: Mapping[JobStatus, tuple[float, float]] = MappingProxyType(
    {
        JobStatus.CREATED: (0.0, 0.0),
        JobStatus.VALIDATING: (0.0, 0.10),
        JobStatus.AWAITING_FACE_SELECTION: (0.10, 0.10),
        JobStatus.PREPROCESSING: (0.10, 0.25),
        JobStatus.QUEUED: (0.25, 0.25),
        JobStatus.GENERATING: (0.25, 0.85),
        JobStatus.RECONSTRUCTING: (0.85, 1.0),
        JobStatus.COMPLETED: (1.0, 1.0),
    }
)


def overall_progress(status: JobStatus, fraction: float = 0.0) -> float:
    """Map progress within ``status`` (0..1) to whole-job progress (0..1)."""
    start, end = _PROGRESS_SPAN.get(status, (0.0, 0.0))
    return round(start + (end - start) * min(max(fraction, 0.0), 1.0), 4)


def can_transition(current: JobStatus, target: JobStatus) -> bool:
    """True if a job may move from ``current`` to ``target``."""
    return target in ALLOWED_TRANSITIONS[current]


def ensure_transition(current: JobStatus, target: JobStatus) -> None:
    """Raise :class:`InvalidJobTransitionError` unless the transition is allowed."""
    if not can_transition(current, target):
        raise InvalidJobTransitionError(f"cannot change job status from {current} to {target}")
