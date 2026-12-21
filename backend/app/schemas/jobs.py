"""Upload and job request/response models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MediaSummary(BaseModel):
    """An uploaded file, without any storage details."""

    id: uuid.UUID
    kind: Literal["video", "audio"]
    original_filename: str | None
    size_bytes: int
    duration_seconds: float
    width: int | None = None
    height: int | None = None
    fps: float | None = None


class CreateJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_id: uuid.UUID
    audio_id: uuid.UUID


class StartJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())

    track_id: uuid.UUID
    model_name: str | None = Field(default=None, description="Defaults to the configured model.")


class FaceTrackOut(BaseModel):
    id: uuid.UUID
    track_index: int
    thumbnail_url: str | None
    max_face_px: int
    visible_seconds: float
    quality_flags: list[str]


class JobError(BaseModel):
    code: str
    message: str
    retryable: bool


class JobOutput(BaseModel):
    url: str
    download_url: str
    duration_seconds: float | None
    size_bytes: int


class JobPlan(BaseModel):
    duration_seconds: float
    fps: int
    frame_count: int
    video_looped: bool
    warnings: list[str]


class JobOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: uuid.UUID
    status: str
    stage: str | None
    progress: float
    cancel_requested: bool
    model_name: str
    model_version: str | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None
    video: MediaSummary | None
    audio: MediaSummary | None
    faces: list[FaceTrackOut]
    selected_track_id: uuid.UUID | None
    plan: JobPlan | None
    error: JobError | None
    output: JobOutput | None


class JobListItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: uuid.UUID
    status: str
    progress: float
    model_name: str
    created_at: datetime
    finished_at: datetime | None
    video_filename: str | None
    audio_filename: str | None
    thumbnail_url: str | None


class JobListResponse(BaseModel):
    items: list[JobListItem]
    total: int
