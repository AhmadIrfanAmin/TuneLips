"""Checks for the external media tools (ffmpeg, ffprobe)."""

from __future__ import annotations

import shutil
import subprocess


def tool_available(binary: str, timeout_seconds: float = 5.0) -> bool:
    """True if ``binary`` is on PATH (or is a path) and ``<binary> -version`` succeeds."""
    path = shutil.which(binary)
    if path is None:
        return False
    try:
        # Fixed argument list and no shell. The binary name comes from server config only.
        result = subprocess.run(  # noqa: S603
            [path, "-version"], capture_output=True, timeout=timeout_seconds, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0
