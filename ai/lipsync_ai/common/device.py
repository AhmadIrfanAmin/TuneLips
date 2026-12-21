"""Runtime GPU/CPU detection. The GPU model and VRAM are never hard-coded."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Literal

DevicePreference = Literal["auto", "cpu", "cuda"]
_BYTES_PER_GB = 1024**3


class DeviceUnavailableError(RuntimeError):
    """Raised when a CUDA device is required but not available."""


@dataclass(frozen=True)
class DeviceInfo:
    """The compute device a worker will use."""

    kind: Literal["cpu", "cuda"]
    name: str
    vram_gb: float | None = None
    index: int | None = None

    @property
    def torch_device(self) -> str:
        """Device string for ``torch.device(...)``, e.g. ``cuda:0`` or ``cpu``."""
        return "cpu" if self.kind == "cpu" else f"cuda:{self.index or 0}"


CPU_DEVICE = DeviceInfo(kind="cpu", name="cpu")


def detect_device(prefer: DevicePreference = "auto") -> DeviceInfo:
    """Return the best available device.

    ``auto`` uses CUDA when torch and a GPU are present, otherwise the CPU.
    ``cuda`` raises :class:`DeviceUnavailableError` when no GPU is usable.
    torch is imported lazily so this works in light environments (e.g. the MacBook).
    """
    if prefer == "cpu":
        return CPU_DEVICE
    try:
        torch = importlib.import_module("torch")
    except ImportError:
        torch = None

    if torch is not None and torch.cuda.is_available():
        index = int(torch.cuda.current_device())
        props = torch.cuda.get_device_properties(index)
        return DeviceInfo(
            kind="cuda",
            name=str(props.name),
            vram_gb=round(float(props.total_memory) / _BYTES_PER_GB, 1),
            index=index,
        )
    if prefer == "cuda":
        reason = "torch is not installed" if torch is None else "no CUDA device is visible"
        raise DeviceUnavailableError(f"CUDA requested but {reason}.")
    return CPU_DEVICE
