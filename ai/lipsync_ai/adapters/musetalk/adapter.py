"""MuseTalk 1.5 adapter.

MuseTalk needs an old, pinned stack (Python 3.10, PyTorch 2.0.1/cu118, mmcv 2.0.1), so it
runs in its own virtual environment. This adapter calls MuseTalk's official script
(``python -m scripts.inference``) as a subprocess. The worker itself stays light and can run
on Colab's default Python.

Facts about the official script that shape this wrapper (read from its source, 2026-12-18):
* Each task's errors are caught and *printed*. The process can exit 0 without output, so
  success is judged by the output file existing.
* Output: ``<result_dir>/v15/<result_name>``. Generated frames are written as PNGs to
  ``<result_dir>/v15/<video_stem>_<audio_stem>/`` first, which we count for progress.
* Paths go through ``os.system`` unquoted, so working paths must have no spaces.
* Defaults for ``--unet_config`` and ``--inference_config`` do not match v1.5, so every path
  is passed explicitly.

Configuration (environment variables, set by the Colab notebook):
    LIPSYNC_MUSETALK_DIR      checkout of github.com/TMElyralab/MuseTalk (with ./models)
    LIPSYNC_MUSETALK_PYTHON   python of the MuseTalk environment
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from lipsync_ai.adapters.base import (
    AdapterCapabilities,
    AdapterError,
    AdapterNotLoadedError,
    CancelCheck,
    GenerationCancelledError,
    GenerationRequest,
    GenerationResult,
    InvalidGenerationInputError,
    ProgressCallback,
)
from lipsync_ai.common.device import DeviceInfo

REQUIRED_WEIGHTS = (
    "musetalkV15/unet.pth",
    "musetalkV15/musetalk.json",
    "sd-vae/config.json",
    "sd-vae/diffusion_pytorch_model.bin",
    "whisper/config.json",
    "whisper/pytorch_model.bin",
    "whisper/preprocessor_config.json",
    "dwpose/dw-ll_ucoco_384.pth",
    "face-parse-bisent/79999_iter.pth",
    "face-parse-bisent/resnet18-5c106cde.pth",
)

DEFAULT_PARAMS: Mapping[str, Any] = {
    "use_float16": True,  # documented to run in 4 GB of VRAM
    "batch_size": 8,
    "extra_margin": 10,  # pixels added below the jaw (more room for open mouths)
    "parsing_mode": "jaw",
    "left_cheek_width": 90,
    "right_cheek_width": 90,
    "vocal_isolation": True,  # Demucs: condition on the singing voice, not the music
}

_ALLOWED_PARSING_MODES = {"jaw", "raw"}
_FRAME_RATE = 25  # MuseTalk is trained on 25 fps; the backend sends 25 fps crops
_LOG_TAIL = 1500


class MuseTalkAdapter:
    """Runs MuseTalk 1.5 on a face-crop video and conditioning audio."""

    def __init__(
        self,
        repo_dir: Path | None = None,
        python: Path | None = None,
        ffmpeg: str = "ffmpeg",
    ) -> None:
        self.repo_dir = repo_dir or Path(os.environ.get("LIPSYNC_MUSETALK_DIR", "MuseTalk"))
        self.python = python or Path(os.environ.get("LIPSYNC_MUSETALK_PYTHON", "python3"))
        self.ffmpeg = ffmpeg
        self._device: DeviceInfo | None = None

    # --- LipSyncAdapter ----------------------------------------------------------------

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            name="musetalk",
            version="1.5",
            face_resolution=256,
            min_vram_gb=4.0,
            requires_gpu=True,
            supports_fp16=True,
            default_params=dict(DEFAULT_PARAMS),
        )

    @property
    def is_loaded(self) -> bool:
        return self._device is not None

    def load(self, device: DeviceInfo, weights_dir: Path | None) -> None:
        """Check the MuseTalk checkout, its environment and its weights.

        The model itself is loaded by the inference subprocess for each job.
        """
        del weights_dir  # weights live in <repo>/models (the notebook links them there)
        if not (self.repo_dir / "scripts" / "inference.py").is_file():
            raise AdapterError(f"MuseTalk checkout not found at {self.repo_dir}")
        python = shutil.which(str(self.python)) or (
            str(self.python) if self.python.is_file() else None
        )
        if python is None:
            raise AdapterError(f"MuseTalk Python not found: {self.python}")
        missing = [w for w in REQUIRED_WEIGHTS if not (self.repo_dir / "models" / w).is_file()]
        if missing:
            raise AdapterError("MuseTalk weights missing: " + ", ".join(missing))
        if shutil.which(self.ffmpeg) is None:
            raise AdapterError("ffmpeg is not installed")
        self._device = device

    def unload(self) -> None:
        self._device = None

    def generate(
        self,
        request: GenerationRequest,
        progress: ProgressCallback,
        should_cancel: CancelCheck,
    ) -> GenerationResult:
        if self._device is None:
            raise AdapterNotLoadedError("call load() before generate()")
        params = self._params(request.params)
        for path in (request.face_video, request.audio):
            if not path.is_file():
                raise InvalidGenerationInputError(f"missing input file: {path.name}")

        started = time.perf_counter()
        work = request.output_dir / "musetalk"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        if " " in str(work):
            raise AdapterError("working directory must not contain spaces (MuseTalk limitation)")
        warnings: list[str] = []

        video = work / "face.mp4"
        shutil.copyfile(request.face_video, video)
        frames_expected = self._frame_count(video)
        audio = work / "audio.wav"
        progress(0.02, "preparing_audio")
        if params["vocal_isolation"]:
            if not self._isolate_vocals(request.audio, audio, work, should_cancel):
                warnings.append("vocal isolation failed; the full song was used")
                self._to_16k_mono(request.audio, audio)
        else:
            self._to_16k_mono(request.audio, audio)

        config = work / "task.yaml"
        # JSON strings are valid YAML scalars, so no YAML library is needed.
        config.write_text(
            "task_0:\n"
            f"  video_path: {json.dumps(str(video))}\n"
            f"  audio_path: {json.dumps(str(audio))}\n"
            '  result_name: "generated.mp4"\n',
            encoding="utf-8",
        )
        results = work / "results"
        command = [
            str(self.python), "-m", "scripts.inference",
            "--inference_config", str(config),
            "--result_dir", str(results),
            "--unet_model_path", str(self.repo_dir / "models/musetalkV15/unet.pth"),
            "--unet_config", str(self.repo_dir / "models/musetalkV15/musetalk.json"),
            "--whisper_dir", str(self.repo_dir / "models/whisper"),
            "--version", "v15",
            "--gpu_id", str(self._device.index or 0),
            "--batch_size", str(params["batch_size"]),
            "--extra_margin", str(params["extra_margin"]),
            "--parsing_mode", str(params["parsing_mode"]),
            "--left_cheek_width", str(params["left_cheek_width"]),
            "--right_cheek_width", str(params["right_cheek_width"]),
        ]  # fmt: skip
        if params["use_float16"]:
            command.append("--use_float16")

        log_path = work / "musetalk.log"
        frames_dir = results / "v15" / "face_audio"
        output = results / "v15" / "generated.mp4"
        peak_mb = self._run(command, log_path, frames_dir, frames_expected, progress, should_cancel)

        if not output.is_file() or output.stat().st_size == 0:
            raise AdapterError("MuseTalk produced no video. Log tail: " + _tail(log_path))
        progress(0.96, "encoding")
        final = request.output_dir / "generated_crop.mp4"
        self._encode_video_only(output, final)
        frames = self._frame_count(final)
        if frames_expected and abs(frames - frames_expected) > 2:
            warnings.append(f"MuseTalk returned {frames} frames, expected {frames_expected}")
        progress(1.0, "generated")
        return GenerationResult(
            output_video=final,
            frames=frames,
            elapsed_seconds=time.perf_counter() - started,
            peak_vram_mb=peak_mb,
            warnings=tuple(warnings),
        )

    # --- helpers -----------------------------------------------------------------------

    @staticmethod
    def _params(given: Mapping[str, Any]) -> dict[str, Any]:
        params = {**DEFAULT_PARAMS, **{k: v for k, v in given.items() if k in DEFAULT_PARAMS}}
        try:
            params["batch_size"] = int(params["batch_size"])
            params["extra_margin"] = int(params["extra_margin"])
            params["left_cheek_width"] = int(params["left_cheek_width"])
            params["right_cheek_width"] = int(params["right_cheek_width"])
        except (TypeError, ValueError):
            raise InvalidGenerationInputError("MuseTalk parameters must be integers") from None
        if not 1 <= params["batch_size"] <= 64:
            raise InvalidGenerationInputError("batch_size must be between 1 and 64")
        if not 0 <= params["extra_margin"] <= 60:
            raise InvalidGenerationInputError("extra_margin must be between 0 and 60")
        if params["parsing_mode"] not in _ALLOWED_PARSING_MODES:
            raise InvalidGenerationInputError("parsing_mode must be 'jaw' or 'raw'")
        params["use_float16"] = bool(params["use_float16"])
        params["vocal_isolation"] = bool(params["vocal_isolation"])
        return params

    def _run(
        self,
        command: list[str],
        log_path: Path,
        frames_dir: Path,
        frames_expected: int,
        progress: ProgressCallback,
        should_cancel: CancelCheck,
    ) -> float | None:
        """Run MuseTalk; report progress; stop on cancel. Returns peak GPU memory (MB)."""
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        peak: float | None = None
        started = time.monotonic()
        with log_path.open("wb") as log:
            process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
                command, cwd=self.repo_dir, stdout=log, stderr=subprocess.STDOUT, env=env
            )
            try:
                while process.poll() is None:
                    if should_cancel():
                        process.terminate()
                        try:
                            process.wait(timeout=20)
                        except subprocess.TimeoutExpired:
                            process.kill()
                        raise GenerationCancelledError("cancel requested")
                    written = len(list(frames_dir.glob("*.png"))) if frames_dir.is_dir() else 0
                    if written and frames_expected:
                        # Frames are written after inference: map them to 60-95 %.
                        progress(0.6 + 0.35 * min(1.0, written / frames_expected), "blending")
                    else:
                        # Model loading and inference: creep towards 60 % over ~2 minutes.
                        elapsed = time.monotonic() - started
                        progress(0.05 + 0.55 * min(1.0, elapsed / 120.0), "generating")
                    used = _gpu_memory_used_mb()
                    if used is not None:
                        peak = max(peak or 0.0, used)
                    time.sleep(1.0)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
        if process.returncode != 0:
            raise AdapterError(f"MuseTalk exited with code {process.returncode}: {_tail(log_path)}")
        return peak

    def _isolate_vocals(
        self, source: Path, target: Path, work: Path, should_cancel: CancelCheck
    ) -> bool:
        """Extract the vocals with Demucs (htdemucs). Returns False on any failure."""
        out_dir = work / "demucs"
        command = [
            str(self.python), "-m", "demucs", "--two-stems", "vocals", "-n", "htdemucs",
            "-o", str(out_dir), str(source),
        ]  # fmt: skip
        try:
            result = subprocess.run(  # noqa: S603
                command, capture_output=True, timeout=900, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        if should_cancel():
            raise GenerationCancelledError("cancel requested")
        vocals = next(iter(out_dir.glob("htdemucs/*/vocals.wav")), None)
        if result.returncode != 0 or vocals is None:
            return False
        self._to_16k_mono(vocals, target)
        return True

    def _to_16k_mono(self, source: Path, target: Path) -> None:
        self._ffmpeg(
            ["-i", str(source), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(target)]
        )

    def _encode_video_only(self, source: Path, target: Path) -> None:
        # Video only (the backend muxes the original song), constant 25 fps, compact
        # enough to upload through a tunnel (Cloudflare quick tunnels cap uploads at 100 MB).
        self._ffmpeg(
            [
                "-i", str(source), "-an", "-r", str(_FRAME_RATE),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                str(target),
            ]
        )  # fmt: skip

    def _ffmpeg(self, args: list[str]) -> None:
        result = subprocess.run(  # noqa: S603
            [self.ffmpeg, "-hide_banner", "-v", "error", "-y", *args],
            capture_output=True,
            timeout=900,
            check=False,
        )
        if result.returncode != 0:
            raise AdapterError("ffmpeg failed: " + result.stderr.decode(errors="replace")[-300:])

    def _frame_count(self, video: Path) -> int:
        ffprobe = shutil.which("ffprobe")
        if ffprobe is None:
            return 0
        result = subprocess.run(  # noqa: S603
            [
                ffprobe, "-v", "error", "-select_streams", "v:0", "-count_packets",
                "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(video),
            ],
            capture_output=True,
            timeout=120,
            check=False,
        )  # fmt: skip
        match = re.search(rb"\d+", result.stdout)
        return int(match.group()) if match else 0


def _tail(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "(no log)"
    return text[-_LOG_TAIL:].strip() or "(empty log)"


def _gpu_memory_used_mb() -> float | None:
    """GPU memory in use on the first GPU (nvidia-smi). None where there is no NVIDIA GPU."""
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return None
    try:
        out = subprocess.run(  # noqa: S603
            [smi, "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-i", "0"],
            capture_output=True,
            timeout=5,
            check=False,
        ).stdout
        return float(out.decode().strip().splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None
