"""Face detection (OpenCV YuNet) and simple identity tracking across sampled frames.

Only the CPU worker imports this module. The API process never loads OpenCV.
All coordinates are normalised to 0..1 of the display frame (after rotation).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from app.media.ffmpeg import Frame, FrameReader

PixelBox = tuple[float, float, float, float, float]  # x, y, w, h (pixels), score


@dataclass(frozen=True)
class Detection:
    """One face in one sampled frame. ``t`` is seconds into the source video."""

    t: float
    x: float
    y: float
    w: float
    h: float
    score: float

    def as_list(self) -> list[float]:
        return [round(v, 4) for v in (self.t, self.x, self.y, self.w, self.h, self.score)]


@dataclass
class Track:
    """The same face followed over time."""

    index: int
    detections: list[Detection] = field(default_factory=list)
    thumbnail: Frame | None = None
    _best_quality: float = 0.0

    @property
    def last(self) -> Detection:
        return self.detections[-1]


class FaceDetector(Protocol):
    def detect(self, frame: Frame) -> list[PixelBox]:
        """Faces in a BGR frame, in pixels."""
        ...


class YuNetDetector:
    """OpenCV's YuNet face detector (MIT licence)."""

    def __init__(self, model_path: Path, score_threshold: float = 0.75) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(
                "Face detection model missing. Run `make models` to download it."
            )
        self._detector = cv2.FaceDetectorYN.create(
            str(model_path), "", (320, 320), score_threshold, 0.3, 50
        )
        self._size: tuple[int, int] = (0, 0)

    def detect(self, frame: Frame) -> list[PixelBox]:
        height, width = frame.shape[:2]
        if (width, height) != self._size:
            self._detector.setInputSize((width, height))
            self._size = (width, height)
        _, faces = self._detector.detect(frame)
        if faces is None:
            return []
        rows = np.asarray(faces, dtype=np.float32).reshape(-1, 15)
        return [(float(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[14])) for r in rows]


def _iou(a: Detection, b: Detection) -> float:
    ax2, ay2, bx2, by2 = a.x + a.w, a.y + a.h, b.x + b.w, b.y + b.h
    iw = max(0.0, min(ax2, bx2) - max(a.x, b.x))
    ih = max(0.0, min(ay2, by2) - max(a.y, b.y))
    inter = iw * ih
    union = a.w * a.h + b.w * b.h - inter
    return inter / union if union > 0 else 0.0


def _center_close(a: Detection, b: Detection) -> bool:
    dx = (a.x + a.w / 2) - (b.x + b.w / 2)
    dy = (a.y + a.h / 2) - (b.y + b.h / 2)
    return math.hypot(dx, dy) < 0.6 * max(a.w, b.w)


class FaceTracker:
    """Greedy IoU tracker. A face unseen for ``max_gap_seconds`` starts a new track."""

    def __init__(self, max_gap_seconds: float = 2.0, iou_threshold: float = 0.25) -> None:
        self.max_gap_seconds = max_gap_seconds
        self.iou_threshold = iou_threshold
        self.tracks: list[Track] = []

    def update(self, t: float, detections: Sequence[Detection], frame: Frame | None = None) -> None:
        active = [tr for tr in self.tracks if t - tr.last.t <= self.max_gap_seconds]
        pairs = sorted(
            (
                (_iou(tr.last, det), ti, di)
                for ti, tr in enumerate(active)
                for di, det in enumerate(detections)
            ),
            reverse=True,
        )
        used_tracks: set[int] = set()
        used_dets: set[int] = set()
        for score, ti, di in pairs:
            if ti in used_tracks or di in used_dets:
                continue
            if score >= self.iou_threshold or _center_close(active[ti].last, detections[di]):
                self._append(active[ti], detections[di], frame)
                used_tracks.add(ti)
                used_dets.add(di)
        for di, det in enumerate(detections):
            if di not in used_dets:
                track = Track(index=len(self.tracks))
                self._append(track, det, frame)
                self.tracks.append(track)

    @staticmethod
    def _append(track: Track, det: Detection, frame: Frame | None) -> None:
        track.detections.append(det)
        quality = det.score * det.w * det.h
        if frame is not None and quality > track._best_quality:
            track._best_quality = quality
            track.thumbnail = face_thumbnail(frame, det)

    def finish(self, max_tracks: int = 8) -> list[Track]:
        """Return the useful tracks, longest-visible first, re-indexed from 0."""
        tracks = [tr for tr in self.tracks if len(tr.detections) >= 2] or list(self.tracks)
        tracks.sort(key=lambda tr: len(tr.detections), reverse=True)
        tracks = tracks[:max_tracks]
        for index, track in enumerate(tracks):
            track.index = index
        return tracks


def face_thumbnail(frame: Frame, det: Detection, size: int = 192) -> Frame:
    """A square crop around the face with some margin."""
    height, width = frame.shape[:2]
    side = max(det.w * width, det.h * height) * 1.5
    cx, cy = (det.x + det.w / 2) * width, (det.y + det.h / 2) * height
    x0, y0 = int(max(0, cx - side / 2)), int(max(0, cy - side / 2))
    x1, y1 = int(min(width, cx + side / 2)), int(min(height, cy + side / 2))
    crop = frame[y0:y1, x0:x1]
    if crop.size == 0:
        crop = frame
    return np.asarray(cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA), dtype=np.uint8)


def even(value: float) -> int:
    """Round to the nearest even integer (at least 2), as yuv420p needs."""
    return max(2, round(value / 2) * 2)


def detect_tracks(
    ffmpeg: str,
    video: Path,
    display_width: int,
    display_height: int,
    duration_seconds: float,
    detector: FaceDetector,
    *,
    sample_fps: float = 2.0,
    analysis_width: int = 640,
    progress: Callable[[float], None] | None = None,
) -> list[Track]:
    """Detect and track faces in the first ``duration_seconds`` of ``video``."""
    width = min(analysis_width, even(display_width))
    height = even(width * display_height / max(display_width, 1))
    tracker = FaceTracker()
    expected = max(1, int(duration_seconds * sample_fps))
    filters = f"trim=duration={duration_seconds:.3f},fps={sample_fps}"
    with FrameReader(ffmpeg, video, width, height, filters=filters) as reader:
        for index, frame in enumerate(reader):
            t = index / sample_fps
            detections = [
                Detection(t, x / width, y / height, w / width, h / height, score)
                for x, y, w, h, score in detector.detect(frame)
                if w > 0 and h > 0
            ]
            tracker.update(t, detections, frame)
            if progress and index % 10 == 0:
                progress(min(1.0, index / expected))
    return tracker.finish()


def visible_segments(
    detections: Iterable[Detection], sample_fps: float, max_gap: float = 1.0
) -> list[list[float]]:
    """Merge detection times into [start, end] ranges where the face is visible."""
    step = 1.0 / sample_fps
    segments: list[list[float]] = []
    for det in detections:
        if segments and det.t - segments[-1][1] <= max(max_gap, step * 1.5):
            segments[-1][1] = det.t + step
        else:
            segments.append([det.t, det.t + step])
    return [[round(a, 3), round(b, 3)] for a, b in segments]
