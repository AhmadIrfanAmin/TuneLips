"""Models the platform knows about, by name and version only.

The backend never imports model code. Adding a model means adding an entry here and an
adapter in ``ai/``. Enabling it is a configuration change (``LIPSYNC_ENABLED_MODELS``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class ModelSpec:
    """Public description of a lip-sync model."""

    name: str
    version: str
    display_name: str
    description: str
    development_only: bool = False


MODEL_CATALOG: Mapping[str, ModelSpec] = MappingProxyType(
    {
        "musetalk": ModelSpec(
            name="musetalk",
            version="1.5",
            display_name="MuseTalk 1.5",
            description="Single-step latent inpainting of the mouth region (256 px face).",
        ),
        "mock": ModelSpec(
            name="mock",
            version="0",
            display_name="Mock (development only)",
            description=(
                "Returns the face unchanged. Tests the whole pipeline without a GPU. "
                "It does not move the mouth."
            ),
            development_only=True,
        ),
    }
)
