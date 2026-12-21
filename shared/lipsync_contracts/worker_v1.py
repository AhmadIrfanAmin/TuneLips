"""Worker contract v1: messages exchanged between the backend and a GPU worker.

Flow (the worker always initiates, so it can run behind NAT, e.g. on Colab):

1. Worker -> ``POST /api/v1/worker/lease`` with :class:`LeaseRequest`.
   Backend -> :class:`JobSpec` (or HTTP 204 when no work is available).
2. Worker downloads every :class:`InputFile` from its short-lived signed URL.
3. Worker -> ``POST .../heartbeat`` with :class:`Heartbeat` at least every
   ``heartbeat_interval_seconds``. Backend -> :class:`HeartbeatResponse` (may request cancel).
4. Worker uploads each output to its :class:`OutputTarget` URL, then sends
   :class:`CompleteRequest`, or :class:`FailRequest` on error.

Must stay compatible with Python 3.10 (Colab and model environments).
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Final, Literal
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

CONTRACT_VERSION: Final = "1"

_SHA256 = r"^[0-9a-f]{64}$"
_ADAPTER_NAME = r"^[a-z0-9_]{1,50}$"
_ADAPTER_VERSION = r"^[0-9A-Za-z._-]{1,20}$"


class _Contract(BaseModel):
    """Base for contract messages: unknown fields are rejected and instances are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class InputRole(str, Enum):
    """What an input file is used for."""

    FACE_CROP_VIDEO = "face_crop_video"
    CROP_BOXES = "crop_boxes"
    CONDITIONING_AUDIO = "conditioning_audio"


class OutputRole(str, Enum):
    """What an output file contains."""

    GENERATED_CROP_VIDEO = "generated_crop_video"


class WorkerErrorCode(str, Enum):
    """Machine-readable reasons a worker reports for a failed job."""

    GPU_OUT_OF_MEMORY = "gpu_out_of_memory"
    MODEL_ERROR = "model_error"
    INPUT_DOWNLOAD_FAILED = "input_download_failed"
    INPUT_INVALID = "input_invalid"
    OUTPUT_UPLOAD_FAILED = "output_upload_failed"
    CANCELLED = "cancelled"
    INTERNAL_ERROR = "internal_error"


class AdapterRef(_Contract):
    """Identifies a model adapter by name and version, e.g. ``musetalk`` / ``1.5``."""

    name: str = Field(pattern=_ADAPTER_NAME)
    version: str = Field(pattern=_ADAPTER_VERSION)


class AdapterCapability(AdapterRef):
    """An adapter a worker can run, and its requirements."""

    min_vram_gb: float = Field(ge=0)
    face_resolution: int = Field(gt=0)


class WorkerCapabilities(_Contract):
    """What a worker advertises when asking for work."""

    worker_version: str = Field(min_length=1, max_length=50)
    gpu_name: str | None = Field(default=None, max_length=100)
    gpu_vram_gb: float | None = Field(default=None, ge=0)
    adapters: list[AdapterCapability] = Field(min_length=1)


class LeaseRequest(_Contract):
    """Body of ``POST /worker/lease``."""

    contract_version: Literal["1"] = CONTRACT_VERSION
    capabilities: WorkerCapabilities


class InputFile(_Contract):
    """An input the worker must download, then verify against ``sha256``."""

    role: InputRole
    url: AnyHttpUrl
    sha256: str = Field(pattern=_SHA256)
    size_bytes: int = Field(ge=0)
    content_type: str = Field(min_length=1, max_length=100)


class OutputTarget(_Contract):
    """Where the worker must upload an output (HTTP PUT to ``upload_url``)."""

    role: OutputRole
    upload_url: AnyHttpUrl
    max_bytes: int = Field(gt=0)
    content_type: str = Field(min_length=1, max_length=100)


class JobSpec(_Contract):
    """A leased job: everything the worker needs, and nothing about backend internals."""

    contract_version: Literal["1"] = CONTRACT_VERSION
    job_id: UUID
    attempt: int = Field(ge=1)
    lease_expires_at: datetime
    heartbeat_interval_seconds: int = Field(ge=1, le=60)
    model: AdapterRef
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int = Field(ge=0)
    inputs: list[InputFile] = Field(min_length=1)
    outputs: list[OutputTarget] = Field(min_length=1)

    @model_validator(mode="after")
    def _roles_are_unique(self) -> JobSpec:
        for label, roles in (
            ("inputs", [item.role for item in self.inputs]),
            ("outputs", [item.role for item in self.outputs]),
        ):
            if len(roles) != len(set(roles)):
                raise ValueError(f"duplicate roles in {label}")
        return self


class Heartbeat(_Contract):
    """Progress report sent while a job runs."""

    progress: float = Field(ge=0.0, le=1.0)
    stage: str = Field(min_length=1, max_length=50)
    message: str | None = Field(default=None, max_length=200)


class HeartbeatResponse(_Contract):
    """Backend reply to a heartbeat. ``cancel=True`` means stop and report ``cancelled``."""

    cancel: bool
    lease_expires_at: datetime


class UploadedOutput(_Contract):
    """Describes an output the worker has uploaded."""

    role: OutputRole
    sha256: str = Field(pattern=_SHA256)
    size_bytes: int = Field(ge=0)


class GenerationMetrics(_Contract):
    """Measurements recorded for reproducibility and benchmarking."""

    adapter: AdapterRef
    elapsed_seconds: float = Field(ge=0)
    frames: int = Field(ge=0)
    gpu_name: str | None = Field(default=None, max_length=100)
    peak_vram_mb: float | None = Field(default=None, ge=0)
    warnings: list[str] = Field(default_factory=list, max_length=50)


class CompleteRequest(_Contract):
    """Body of ``POST /worker/jobs/{id}/complete``."""

    outputs: list[UploadedOutput] = Field(min_length=1)
    metrics: GenerationMetrics


class FailRequest(_Contract):
    """Body of ``POST /worker/jobs/{id}/fail``. ``message`` must not contain secrets or paths."""

    error_code: WorkerErrorCode
    message: str = Field(min_length=1, max_length=500)
    retryable: bool


CONTRACT_MODELS: tuple[type[BaseModel], ...] = (
    LeaseRequest,
    JobSpec,
    Heartbeat,
    HeartbeatResponse,
    CompleteRequest,
    FailRequest,
)
