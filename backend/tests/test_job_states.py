from __future__ import annotations

import itertools

import pytest

from app.domain.jobs import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATUSES,
    InvalidJobTransitionError,
    JobStatus,
    can_transition,
    ensure_transition,
)

HAPPY_PATH = [
    JobStatus.CREATED,
    JobStatus.VALIDATING,
    JobStatus.AWAITING_FACE_SELECTION,
    JobStatus.PREPROCESSING,
    JobStatus.QUEUED,
    JobStatus.GENERATING,
    JobStatus.RECONSTRUCTING,
    JobStatus.COMPLETED,
]


def test_every_status_has_a_transition_entry() -> None:
    assert set(ALLOWED_TRANSITIONS) == set(JobStatus)


def test_happy_path_is_allowed() -> None:
    for current, target in itertools.pairwise(HAPPY_PATH):
        ensure_transition(current, target)


@pytest.mark.parametrize("status", sorted(TERMINAL_STATUSES))
def test_terminal_statuses_are_final(status: JobStatus) -> None:
    assert ALLOWED_TRANSITIONS[status] == frozenset()


@pytest.mark.parametrize(
    "status", [s for s in JobStatus if s not in TERMINAL_STATUSES and s != JobStatus.FAILED]
)
def test_active_jobs_can_fail_or_be_cancelled(status: JobStatus) -> None:
    assert can_transition(status, JobStatus.FAILED)
    assert can_transition(status, JobStatus.CANCELLED)


def test_expired_lease_requeues_and_failed_job_can_retry() -> None:
    assert can_transition(JobStatus.GENERATING, JobStatus.QUEUED)
    assert can_transition(JobStatus.FAILED, JobStatus.QUEUED)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (JobStatus.CREATED, JobStatus.COMPLETED),
        (JobStatus.QUEUED, JobStatus.RECONSTRUCTING),
        (JobStatus.COMPLETED, JobStatus.QUEUED),
        (JobStatus.CANCELLED, JobStatus.QUEUED),
    ],
)
def test_invalid_transitions_raise_conflict(current: JobStatus, target: JobStatus) -> None:
    with pytest.raises(InvalidJobTransitionError) as info:
        ensure_transition(current, target)
    assert info.value.status_code == 409
