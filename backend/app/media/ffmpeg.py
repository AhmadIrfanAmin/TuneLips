"""ffmpeg helpers: one-shot commands, and streaming raw frames in and out through pipes.

Frames are streamed, so a long 1080p video never has to fit in memory. ffmpeg applies
rotation metadata automatically, so frames come out in display orientation.
"""

from __future__ import annotations

import contextlib
import shutil
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import IO, Self

import numpy as np
import numpy.typing as npt

from app.core.logging import get_logger

Frame = npt.NDArray[np.uint8]
logger = get_logger("app.media.ffmpeg")


class MediaProcessingError(RuntimeError):
    """An ffmpeg step failed."""


def _executable(binary: str) -> str:
    path = shutil.which(binary)
    if path is None:
        raise MediaProcessingError(f"{binary} is not installed")
    return path


def _stderr_tail(handle: IO[bytes]) -> str:
    handle.seek(0)
    text = handle.read().decode("utf-8", errors="replace").strip()
    return text[-500:]


def run_ffmpeg(ffmpeg: str, args: Sequence[str], *, timeout: float = 600.0) -> None:
    """Run ffmpeg with ``args`` (no shell). Raise :class:`MediaProcessingError` on failure."""
    command = [_executable(ffmpeg), "-hide_banner", "-nostdin", "-v", "error", "-y", *args]
    with tempfile.TemporaryFile() as stderr:
        try:
            result = subprocess.run(command, stderr=stderr, timeout=timeout, check=False)  # noqa: S603
        except subprocess.TimeoutExpired:
            raise MediaProcessingError("ffmpeg timed out") from None
        if result.returncode != 0:
            logger.warning(
                "ffmpeg_failed", returncode=result.returncode, stderr=_stderr_tail(stderr)
            )
            raise MediaProcessingError("ffmpeg failed")


class FrameReader:
    """Decode a video into BGR frames of a known size."""

    def __init__(
        self,
        ffmpeg: str,
        source: Path,
        width: int,
        height: int,
        *,
        filters: str | None = None,
    ) -> None:
        self.width, self.height = width, height
        self._frame_bytes = width * height * 3
        vf = f"{filters},scale={width}:{height}" if filters else f"scale={width}:{height}"
        self._stderr = tempfile.TemporaryFile()  # noqa: SIM115 - closed in close()
        command = [
            _executable(ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(source),
            "-vf",
            vf,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-",
        ]
        self._process = subprocess.Popen(  # noqa: S603
            command, stdout=subprocess.PIPE, stderr=self._stderr
        )

    def __iter__(self) -> Iterator[Frame]:
        stdout = self._process.stdout
        if stdout is None:
            raise MediaProcessingError("ffmpeg output pipe missing")
        while True:
            data = stdout.read(self._frame_bytes)
            if len(data) < self._frame_bytes:
                return
            yield np.frombuffer(data, dtype=np.uint8).reshape(self.height, self.width, 3)

    def close(self) -> None:
        """Stop ffmpeg and release resources."""
        if self._process.poll() is None:
            self._process.kill()
        self._process.wait(timeout=30)
        if self._process.stdout:
            self._process.stdout.close()
        self._stderr.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class FrameWriter:
    """Encode BGR frames to H.264 MP4, optionally muxing an audio file."""

    def __init__(
        self,
        ffmpeg: str,
        target: Path,
        width: int,
        height: int,
        fps: float,
        *,
        audio: Path | None = None,
        duration_seconds: float | None = None,
        metadata: Mapping[str, str] | None = None,
        crf: int = 18,
        preset: str = "veryfast",
    ) -> None:
        if width % 2 or height % 2:
            raise ValueError("width and height must be even for yuv420p")
        self.width, self.height = width, height
        self.frames_written = 0
        command = [
            _executable(ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(fps),
            "-i",
            "-",
        ]
        if audio is not None:
            command += ["-i", str(audio)]
        command += ["-map", "0:v:0"]
        if audio is not None:
            command += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
        command += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
        if duration_seconds is not None:
            command += ["-t", f"{duration_seconds:.3f}"]
        for key, value in (metadata or {}).items():
            command += ["-metadata", f"{key}={value}"]
        command += ["-movflags", "+faststart", str(target)]
        self._stderr = tempfile.TemporaryFile()  # noqa: SIM115 - closed in close()
        self._process = subprocess.Popen(  # noqa: S603
            command, stdin=subprocess.PIPE, stderr=self._stderr
        )

    def write(self, frame: Frame) -> None:
        """Append one frame (``height x width x 3`` BGR)."""
        if frame.shape != (self.height, self.width, 3):
            raise ValueError(f"frame shape {frame.shape} != {(self.height, self.width, 3)}")
        stdin = self._process.stdin
        if stdin is None:
            raise MediaProcessingError("ffmpeg input pipe missing")
        try:
            stdin.write(np.ascontiguousarray(frame).tobytes())
        except BrokenPipeError:
            raise MediaProcessingError("ffmpeg stopped while encoding") from None
        self.frames_written += 1

    def close(self, timeout: float = 600.0) -> None:
        """Finish encoding. Raise :class:`MediaProcessingError` if ffmpeg failed."""
        if self._process.stdin and not self._process.stdin.closed:
            with contextlib.suppress(BrokenPipeError):
                self._process.stdin.close()
        try:
            returncode = self._process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._process.kill()
            raise MediaProcessingError("ffmpeg timed out while encoding") from None
        tail = _stderr_tail(self._stderr)
        self._stderr.close()
        if returncode != 0:
            logger.warning("ffmpeg_encode_failed", returncode=returncode, stderr=tail)
            raise MediaProcessingError("ffmpeg failed while encoding")

    def abort(self) -> None:
        """Stop without finishing (on errors)."""
        if self._process.poll() is None:
            self._process.kill()
        self._process.wait(timeout=30)
        self._stderr.close()
