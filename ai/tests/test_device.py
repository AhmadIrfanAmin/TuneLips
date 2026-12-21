from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from lipsync_ai.common.device import CPU_DEVICE, DeviceUnavailableError, detect_device


def fake_torch(available: bool) -> SimpleNamespace:
    props = SimpleNamespace(name="Tesla T4", total_memory=15 * 1024**3 + 1)
    cuda = SimpleNamespace(
        is_available=lambda: available,
        current_device=lambda: 0,
        get_device_properties=lambda index: props,
    )
    return SimpleNamespace(cuda=cuda)


def test_falls_back_to_cpu_without_torch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)  # makes `import torch` raise ImportError
    assert detect_device() == CPU_DEVICE


def test_detects_cuda_gpu_and_vram(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", fake_torch(available=True))
    device = detect_device()
    assert device.kind == "cuda"
    assert device.name == "Tesla T4"
    assert device.vram_gb == 15.0
    assert device.torch_device == "cuda:0"


def test_cpu_preference_skips_gpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", fake_torch(available=True))
    assert detect_device("cpu") == CPU_DEVICE


@pytest.mark.parametrize("torch_module", [None, fake_torch(available=False)])
def test_cuda_preference_raises_when_unavailable(
    monkeypatch: pytest.MonkeyPatch, torch_module: object
) -> None:
    monkeypatch.setitem(sys.modules, "torch", torch_module)
    with pytest.raises(DeviceUnavailableError):
        detect_device("cuda")
