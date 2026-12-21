"""Find adapters by name and choose those that fit the current device.

Adapters are registered by import path (``"module:ClassName"``), so a model's heavy
dependencies are imported only when that adapter is actually created.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Iterable, Mapping
from typing import cast

from lipsync_ai.adapters.base import LipSyncAdapter
from lipsync_ai.common.device import DeviceInfo

AdapterFactory = Callable[[], LipSyncAdapter]
AdapterEntry = str | AdapterFactory

BUILTIN_ADAPTERS: Mapping[str, str] = {
    "mock": "lipsync_ai.adapters.mock:MockAdapter",
    "musetalk": "lipsync_ai.adapters.musetalk.adapter:MuseTalkAdapter",
}


class UnknownAdapterError(KeyError):
    """No adapter is registered under the requested name."""


class AdapterRegistry:
    """Maps adapter names to factories or import paths."""

    def __init__(self, entries: Mapping[str, AdapterEntry]) -> None:
        self._entries = dict(entries)

    def names(self) -> list[str]:
        """Registered adapter names, sorted."""
        return sorted(self._entries)

    def create(self, name: str) -> LipSyncAdapter:
        """Instantiate the adapter called ``name`` (does not load weights)."""
        try:
            entry = self._entries[name]
        except KeyError:
            raise UnknownAdapterError(name) from None
        if isinstance(entry, str):
            module_name, _, attr = entry.partition(":")
            factory = cast(AdapterFactory, getattr(importlib.import_module(module_name), attr))
        else:
            factory = entry
        return factory()

    def supported_on(self, device: DeviceInfo, names: Iterable[str]) -> list[LipSyncAdapter]:
        """Create the adapters from ``names`` whose requirements ``device`` meets."""
        selected: list[LipSyncAdapter] = []
        for name in names:
            adapter = self.create(name)
            caps = adapter.capabilities()
            if caps.requires_gpu and device.kind != "cuda":
                continue
            if caps.min_vram_gb > 0 and (device.vram_gb or 0.0) < caps.min_vram_gb:
                continue
            selected.append(adapter)
        return selected


def default_registry() -> AdapterRegistry:
    """A registry with the built-in adapters."""
    return AdapterRegistry(BUILTIN_ADAPTERS)
