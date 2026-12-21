"""Read media facts with ffprobe."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any


class MediaProbeError(RuntimeError):
    """ffprobe could not read the file."""


@dataclass(frozen=True)
class VideoInfo:
    codec: str
    width: int  # as stored
    height: int
    display_width: int  # after rotation metadata is applied
    display_height: int
    fps: float
    rotation: int


@dataclass(frozen=True)
class AudioInfo:
    codec: str
    sample_rate: int
    channels: int


@dataclass(frozen=True)
class MediaProbe:
    format_names: tuple[str, ...]
    duration_seconds: float
    video: VideoInfo | None
    audio: AudioInfo | None

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe form, stored on the media row."""
        data = asdict(self)
        data["format_names"] = list(self.format_names)
        return data


def _rate(value: str | None) -> float:
    if not value or value in {"0/0", "0"}:
        return 0.0
    try:
        return float(Fraction(value))
    except (ValueError, ZeroDivisionError):
        return 0.0


def _rotation(stream: dict[str, Any]) -> int:
    for side in stream.get("side_data_list", []) or []:
        if "rotation" in side:
            return round(float(side["rotation"])) % 360
    rotate = (stream.get("tags") or {}).get("rotate")
    return int(rotate) % 360 if rotate else 0


def parse_probe(raw: dict[str, Any]) -> MediaProbe:
    """Turn ffprobe JSON into :class:`MediaProbe`. Uses the first video and audio stream."""
    streams = raw.get("streams") or []
    fmt = raw.get("format") or {}
    video = audio = None
    durations = [float(fmt["duration"])] if fmt.get("duration") else []

    for stream in streams:
        kind = stream.get("codec_type")
        if (
            kind == "video"
            and video is None
            and not (stream.get("disposition") or {}).get("attached_pic")
        ):
            width, height = int(stream.get("width", 0)), int(stream.get("height", 0))
            rotation = _rotation(stream)
            swapped = rotation in (90, 270)
            fps = _rate(stream.get("avg_frame_rate")) or _rate(stream.get("r_frame_rate"))
            video = VideoInfo(
                codec=str(stream.get("codec_name", "")),
                width=width,
                height=height,
                display_width=height if swapped else width,
                display_height=width if swapped else height,
                fps=round(fps, 3),
                rotation=rotation,
            )
        elif kind == "audio" and audio is None:
            audio = AudioInfo(
                codec=str(stream.get("codec_name", "")),
                sample_rate=int(stream.get("sample_rate", 0) or 0),
                channels=int(stream.get("channels", 0) or 0),
            )
        if stream.get("duration") and not durations:
            durations.append(float(stream["duration"]))

    names = tuple(str(fmt.get("format_name", "")).split(","))
    return MediaProbe(
        format_names=names,
        duration_seconds=round(durations[0], 3) if durations else 0.0,
        video=video,
        audio=audio,
    )


def probe_file(path: Path, ffprobe_binary: str = "ffprobe", timeout: float = 30.0) -> MediaProbe:
    """Run ffprobe on ``path``."""
    executable = shutil.which(ffprobe_binary)
    if executable is None:
        raise MediaProbeError("ffprobe is not installed")
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [
                executable,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise MediaProbeError("ffprobe timed out") from None
    if result.returncode != 0:
        raise MediaProbeError("file could not be read as media")
    try:
        return parse_probe(json.loads(result.stdout))
    except (ValueError, TypeError, KeyError):
        raise MediaProbeError("unexpected ffprobe output") from None
