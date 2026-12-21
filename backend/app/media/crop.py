"""Plan a stable square crop of the selected face for every output frame."""

from __future__ import annotations

import bisect
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

Vector = npt.NDArray[np.float64]


@dataclass(frozen=True)
class CropBox:
    """Crop square in pixels of the base video. ``visible`` is False where the face is absent."""

    x: int
    y: int
    size: int
    visible: bool

    def as_list(self) -> list[int]:
        return [self.x, self.y, self.size, int(self.visible)]


def _interpolate(
    times: Sequence[float], values: Vector, t: float, max_gap: float, tolerance: float
) -> tuple[Vector, bool] | None:
    """Linear interpolation of ``values`` at ``t``. Returns None if ``t`` is in a long gap."""
    i = bisect.bisect_left(times, t)
    if i < len(times) and abs(times[i] - t) < 1e-9:
        return values[i], True
    if 0 < i < len(times):
        t0, t1 = times[i - 1], times[i]
        if t1 - t0 <= max_gap:
            w = (t - t0) / (t1 - t0)
            return values[i - 1] * (1 - w) + values[i] * w, True
        return None
    nearest = 0 if i == 0 else len(times) - 1
    if abs(times[nearest] - t) <= tolerance:
        return values[nearest], True
    return None


def plan_crop_boxes(
    detections: Sequence[Sequence[float]],
    *,
    frame_width: int,
    frame_height: int,
    fps: float,
    frame_count: int,
    source_duration: float,
    looped: bool,
    scale: float = 1.8,
    max_gap: float = 1.2,
    tolerance: float = 0.6,
    smoothing_frames: int = 7,
) -> list[CropBox]:
    """One crop box per output frame for a face track.

    ``detections`` are ``[t, x, y, w, h, score]`` rows normalised to 0..1, with ``t`` in
    source-video seconds. When the song is longer than the video, the video is looped,
    so output time maps back to ``t % source_duration``.
    """
    if not detections:
        raise ValueError("track has no detections")
    rows = sorted(detections, key=lambda r: r[0])
    times = [float(r[0]) for r in rows]
    centers = np.array(
        [[(r[1] + r[3] / 2) * frame_width, (r[2] + r[4] / 2) * frame_height] for r in rows],
        dtype=np.float64,
    )
    largest = max(max(r[3] * frame_width, r[4] * frame_height) for r in rows)
    side = int(min(largest * scale, frame_width, frame_height)) // 2 * 2
    side = max(side, 2)

    raw: list[Vector | None] = []
    visible: list[bool] = []
    for i in range(frame_count):
        t = i / fps
        if looped and source_duration > 0:
            t = t % source_duration
        hit = _interpolate(times, centers, t, max_gap, tolerance)
        raw.append(None if hit is None else hit[0])
        visible.append(hit is not None)

    # Hold the nearest known centre through gaps, so the crop video is continuous.
    last: Vector = next((c for c in raw if c is not None), centers[0])
    filled: list[Vector] = []
    for center in raw:
        if center is not None:
            last = center
        filled.append(last)
    path = np.array(filled)

    if smoothing_frames > 1 and len(path) > 1:
        window = min(smoothing_frames, len(path))
        kernel = np.ones(window) / window
        pad = window // 2
        for axis in range(2):
            padded = np.pad(path[:, axis], (pad, window - 1 - pad), mode="edge")
            path[:, axis] = np.convolve(padded, kernel, mode="valid")

    boxes = []
    for (cx, cy), is_visible in zip(path, visible, strict=True):
        x = round(min(max(cx - side / 2, 0), frame_width - side))
        y = round(min(max(cy - side / 2 + side * 0.05, 0), frame_height - side))
        boxes.append(CropBox(x=x, y=y, size=side, visible=is_visible))
    return boxes
