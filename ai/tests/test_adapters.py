from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from lipsync_ai.adapters.base import (
    AdapterNotLoadedError,
    GenerationCancelledError,
    GenerationRequest,
    InvalidGenerationInputError,
    LipSyncAdapter,
)
from lipsync_ai.adapters.mock import MockAdapter
from lipsync_ai.adapters.registry import AdapterRegistry, UnknownAdapterError, default_registry
from lipsync_ai.common.device import CPU_DEVICE, DeviceInfo

T4 = DeviceInfo(kind="cuda", name="Tesla T4", vram_gb=15.0, index=0)


@pytest.fixture
def request_files(tmp_path: Path) -> GenerationRequest:
    video = tmp_path / "crop.mp4"
    audio = tmp_path / "vocals.wav"
    video.write_bytes(b"fake-video-bytes")
    audio.write_bytes(b"fake-audio-bytes")
    return GenerationRequest(
        face_video=video, audio=audio, output_dir=tmp_path / "out", params={"step_delay": 0}
    )


def test_mock_adapter_satisfies_protocol() -> None:
    assert isinstance(MockAdapter(), LipSyncAdapter)


def test_generate_requires_load(request_files: GenerationRequest) -> None:
    with pytest.raises(AdapterNotLoadedError):
        MockAdapter().generate(request_files, lambda p, s: None, lambda: False)


def test_generate_copies_input_and_reports_progress(request_files: GenerationRequest) -> None:
    adapter = MockAdapter()
    adapter.load(CPU_DEVICE, None)
    seen: list[float] = []
    result = adapter.generate(request_files, lambda p, s: seen.append(p), lambda: False)

    assert result.output_video.read_bytes() == b"fake-video-bytes"
    assert seen == sorted(seen)
    assert seen[-1] == 1.0
    assert result.warnings


def test_generate_honours_cancellation(request_files: GenerationRequest) -> None:
    adapter = MockAdapter()
    adapter.load(CPU_DEVICE, None)
    with pytest.raises(GenerationCancelledError):
        adapter.generate(request_files, lambda p, s: None, lambda: True)
    assert not (request_files.output_dir / MockAdapter.OUTPUT_FILENAME).exists()


def test_generate_rejects_missing_input(request_files: GenerationRequest) -> None:
    adapter = MockAdapter()
    adapter.load(CPU_DEVICE, None)
    missing = replace(request_files, audio=request_files.audio.with_name("nope.wav"))
    with pytest.raises(InvalidGenerationInputError):
        adapter.generate(missing, lambda p, s: None, lambda: False)


def test_generate_rejects_bad_params(request_files: GenerationRequest) -> None:
    adapter = MockAdapter()
    adapter.load(CPU_DEVICE, None)
    with pytest.raises(InvalidGenerationInputError):
        adapter.generate(
            replace(request_files, params={"steps": 0, "step_delay": 0}),
            lambda p, s: None,
            lambda: False,
        )


def test_unload() -> None:
    adapter = MockAdapter()
    adapter.load(CPU_DEVICE, None)
    adapter.unload()
    assert not adapter.is_loaded


def test_default_registry_creates_mock_lazily() -> None:
    registry = default_registry()
    assert "mock" in registry.names()
    assert isinstance(registry.create("mock"), MockAdapter)


def test_unknown_adapter_raises() -> None:
    with pytest.raises(UnknownAdapterError):
        default_registry().create("does-not-exist")


class _GpuOnlyAdapter(MockAdapter):
    def capabilities(self):  # type: ignore[no-untyped-def]
        return replace(super().capabilities(), name="gpu_only", requires_gpu=True, min_vram_gb=8.0)


class _BigGpuAdapter(MockAdapter):
    def capabilities(self):  # type: ignore[no-untyped-def]
        return replace(super().capabilities(), name="big", requires_gpu=True, min_vram_gb=18.0)


@pytest.mark.parametrize(
    ("device", "expected"),
    [(CPU_DEVICE, ["mock"]), (T4, ["mock", "gpu_only"])],
)
def test_supported_on_filters_by_gpu_and_vram(device: DeviceInfo, expected: list[str]) -> None:
    registry = AdapterRegistry(
        {"mock": MockAdapter, "gpu_only": _GpuOnlyAdapter, "big": _BigGpuAdapter}
    )
    chosen = registry.supported_on(device, ["mock", "gpu_only", "big"])
    assert [a.capabilities().name for a in chosen] == expected
