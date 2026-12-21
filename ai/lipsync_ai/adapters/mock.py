"""A CPU-only stand-in adapter for development and tests.

It returns the input face-crop video unchanged. It exists so the whole pipeline (queue,
worker protocol, reconstruction, UI) can be built and tested on a MacBook without a GPU.
It is never offered as a real model to users.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from lipsync_ai.adapters.base import (
    AdapterCapabilities,
    AdapterNotLoadedError,
    CancelCheck,
    GenerationCancelledError,
    GenerationRequest,
    GenerationResult,
    InvalidGenerationInputError,
    ProgressCallback,
)
from lipsync_ai.common.device import DeviceInfo

_MAX_STEPS = 100


class MockAdapter:
    """Copies the input crop to the output while reporting progress."""

    OUTPUT_FILENAME = "generated_crop.mp4"

    def __init__(self) -> None:
        self._loaded = False

    def capabilities(self) -> AdapterCapabilities:
        """Return capabilities. No GPU or VRAM is required."""
        return AdapterCapabilities(
            name="mock",
            version="0",
            face_resolution=256,
            min_vram_gb=0.0,
            requires_gpu=False,
            supports_fp16=False,
            default_params={"steps": 10, "step_delay": 0.4},
        )

    @property
    def is_loaded(self) -> bool:
        """True after :meth:`load`."""
        return self._loaded

    def load(self, device: DeviceInfo, weights_dir: Path | None) -> None:
        """Nothing to load. Only marks the adapter ready."""
        del device, weights_dir
        self._loaded = True

    def generate(
        self,
        request: GenerationRequest,
        progress: ProgressCallback,
        should_cancel: CancelCheck,
    ) -> GenerationResult:
        """Copy ``face_video`` to the output directory in ``steps`` progress steps."""
        if not self._loaded:
            raise AdapterNotLoadedError("call load() before generate()")
        for path in (request.face_video, request.audio):
            if not path.is_file():
                raise InvalidGenerationInputError(f"missing input file: {path.name}")

        defaults = self.capabilities().default_params
        steps = int(request.params.get("steps", defaults["steps"]))
        # A short pause per step, so progress and cancellation can be seen in the UI.
        delay = float(request.params.get("step_delay", defaults["step_delay"]))
        if not 1 <= steps <= _MAX_STEPS:
            raise InvalidGenerationInputError(f"steps must be between 1 and {_MAX_STEPS}")
        if not 0 <= delay <= 5:
            raise InvalidGenerationInputError("step_delay must be between 0 and 5 seconds")

        started = time.perf_counter()
        for step in range(steps):
            if should_cancel():
                raise GenerationCancelledError("cancel requested")
            progress(step / steps, "generating")
            if delay:
                time.sleep(delay)

        request.output_dir.mkdir(parents=True, exist_ok=True)
        output = request.output_dir / self.OUTPUT_FILENAME
        shutil.copyfile(request.face_video, output)
        progress(1.0, "generated")
        return GenerationResult(
            output_video=output,
            frames=0,
            elapsed_seconds=time.perf_counter() - started,
            warnings=("mock adapter: output is an unchanged copy of the input",),
        )

    def unload(self) -> None:
        """Mark the adapter unloaded."""
        self._loaded = False
