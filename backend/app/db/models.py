"""ORM models for the MVP. See docs/SYSTEM_ARCHITECTURE.md §9.

Every user-owned row has ``owner_id`` from the start, so multi-user support needs no
schema redesign.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.domain.jobs import JobStatus


class MediaKind(StrEnum):
    """What a stored file is."""

    VIDEO = "video"
    AUDIO = "audio"
    OUTPUT = "output"
    THUMBNAIL = "thumbnail"
    INTERMEDIATE = "intermediate"


class ArtifactRole(StrEnum):
    """What a job-owned file is used for."""

    FACE_THUMBNAIL = "face_thumbnail"
    FACE_TRACKS = "face_tracks"  # JSON: all sampled detections per track
    BASE_VIDEO = "base_video"  # constant-fps, trimmed/looped to the song length, no audio
    FACE_CROP_VIDEO = "face_crop_video"  # square crop of the selected face, model input
    CROP_BOXES = "crop_boxes"  # JSON: crop box per frame, for compositing back
    CONDITIONING_AUDIO = "conditioning_audio"  # 16 kHz mono, loudness-normalised
    GENERATED_CROP_VIDEO = "generated_crop_video"  # model output from the GPU worker
    OUTPUT_VIDEO = "output_video"  # final result with the original song


def _enum(enum_cls: type[StrEnum]) -> Enum:
    """Store enums as their string values (portable across SQLite and PostgreSQL)."""
    return Enum(
        enum_cls,
        native_enum=False,
        length=32,
        values_callable=lambda members: [m.value for m in members],
        validate_strings=True,
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class MediaFile(Base):
    __tablename__ = "media_files"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[MediaKind] = mapped_column(_enum(MediaKind))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    probe: Mapped[dict[str, Any] | None]
    # Set for files a job produced (artifacts). Plain column, not a foreign key: jobs
    # already reference media_files, and a second FK would create a cycle.
    job_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    role: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(index=True)
    deleted_at: Mapped[datetime | None]


class Worker(Base):
    __tablename__ = "workers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    capabilities: Mapped[dict[str, Any] | None]
    last_seen_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_created_at", "status", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus), default=JobStatus.CREATED)
    model_name: Mapped[str] = mapped_column(String(50))
    model_version: Mapped[str | None] = mapped_column(String(20))
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)

    video_file_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media_files.id", ondelete="SET NULL")
    )
    audio_file_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media_files.id", ondelete="SET NULL")
    )
    output_file_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media_files.id", ondelete="SET NULL")
    )
    # Plain column, not a foreign key: face_tracks already references jobs, and a second
    # FK would create a cycle. The service layer checks the track belongs to this job.
    selected_track_id: Mapped[uuid.UUID | None]

    progress: Mapped[float] = mapped_column(default=0.0)
    stage: Mapped[str | None] = mapped_column(String(50))
    attempt: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=3)
    lease_worker_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workers.id", ondelete="SET NULL")
    )
    lease_expires_at: Mapped[datetime | None]
    cancel_requested: Mapped[bool] = mapped_column(default=False)

    # Processing plan computed during validation: fps, duration, frame count, warnings.
    plan: Mapped[dict[str, Any] | None]
    # Claim held by a CPU worker while it processes this job's current stage.
    cpu_claim_token: Mapped[uuid.UUID | None]
    cpu_claim_expires_at: Mapped[datetime | None]

    metrics: Mapped[dict[str, Any] | None]
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(500))
    error_retryable: Mapped[bool] = mapped_column(default=False)

    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]

    face_tracks: Mapped[list[FaceTrack]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )
    events: Mapped[list[JobEvent]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="JobEvent.id",
    )


class FaceTrack(Base):
    __tablename__ = "face_tracks"
    __table_args__ = (UniqueConstraint("job_id", "track_index"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    track_index: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[dict[str, Any]]  # average box, normalised 0..1: {x, y, w, h}
    segments: Mapped[list[list[float]]]  # visible time ranges [[start_s, end_s], ...]
    detections: Mapped[int] = mapped_column(default=0)
    max_face_px: Mapped[int] = mapped_column(default=0)
    quality_flags: Mapped[list[str]] = mapped_column(default=list)
    thumbnail_file_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media_files.id", ondelete="SET NULL")
    )

    job: Mapped[Job] = relationship(back_populates="face_tracks")


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    event_type: Mapped[str] = mapped_column(String(50))
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str | None] = mapped_column(String(32))
    data: Mapped[dict[str, Any] | None]

    job: Mapped[Job] = relationship(back_populates="events")
