"""The interface every lip-sync model adapter implements.

The worker talks only to this interface. It never touches MuseTalk (or any other model)
internals. Adapters receive a *face-crop* video of the selected person plus conditioning
audio (16 kHz mono vocals) and return a generated face-crop video. Cropping and
compositing back into the full frame happen outside the adapter.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from lipsync_ai.common.device import DeviceInfo

ProgressCallback = Callable[[float, str], None]
"""Called with (progress 0..1, stage name)."""

CancelCheck = Callable[[], bool]
"""Returns True when the job should stop as soon as possible."""


class AdapterError(Exception):
    """Base class for adapter failures."""


class AdapterNotLoadedError(AdapterError):
    """``generate`` was called before ``load``."""


class InvalidGenerationInputError(AdapterError):
    """The inputs are missing or unusable for this model."""


class GenerationCancelledError(AdapterError):
    """Generation stopped because cancellation was requested."""


@dataclass(frozen=True)
class AdapterCapabilities:
    """Static facts about an adapter, available without loading weights."""

    name: str
    version: str
    face_resolution: int
    min_vram_gb: float
    requires_gpu: bool
    supports_fp16: bool
    default_params: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GenerationRequest:
    """Inputs for one generation run. All paths are local to the worker."""

    face_video: Path
    audio: Path
    output_dir: Path
    crop_boxes: Path | None = None
    params: Mapping[str, Any] = field(default_factory=dict)
    seed: int = 0


@dataclass(frozen=True)
class GenerationResult:
    """What an adapter produced, plus measurements for reproducibility."""

    output_video: Path
    frames: int
    elapsed_seconds: float
    peak_vram_mb: float | None = None
    warnings: tuple[str, ...] = ()


@runtime_checkable
class LipSyncAdapter(Protocol):
    """A lip-sync model behind a stable interface."""

    def capabilities(self) -> AdapterCapabilities:
        """Return static capabilities. Must not load weights or import heavy frameworks."""
        ...

    @property
    def is_loaded(self) -> bool:
        """True once :meth:`load` has succeeded and :meth:`unload` has not been called."""
        ...

    def load(self, device: DeviceInfo, weights_dir: Path | None) -> None:
        """Load weights onto ``device``. Called once per worker process per model."""
        ...

    def generate(
        self,
        request: GenerationRequest,
        progress: ProgressCallback,
        should_cancel: CancelCheck,
    ) -> GenerationResult:
        """Run generation. Check ``should_cancel`` between chunks and raise
        :class:`GenerationCancelledError` when it returns True."""
        ...

    def unload(self) -> None:
        """Free model memory (including GPU memory)."""
        ...
