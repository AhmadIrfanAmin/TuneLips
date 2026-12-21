"""MuseTalk adapter tests against a *fake* MuseTalk checkout.

The fake ``scripts/inference.py`` mimics the official script's interface and its quirks
(writes PNG frames, then ``<result_dir>/v15/<result_name>``, and can "fail" while exiting 0).
The real model only runs on a GPU (Colab). These tests cover everything around it.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from lipsync_ai.adapters.base import (
    AdapterError,
    GenerationCancelledError,
    GenerationRequest,
    InvalidGenerationInputError,
)
from lipsync_ai.adapters.musetalk.adapter import REQUIRED_WEIGHTS, MuseTalkAdapter
from lipsync_ai.adapters.registry import default_registry
from lipsync_ai.common.device import DeviceInfo

GPU = DeviceInfo(kind="cuda", name="Fake T4", vram_gb=15.0, index=0)

FAKE_INFERENCE = textwrap.dedent(
    """
    import argparse, json, os, shutil, sys, time
    from pathlib import Path

    p = argparse.ArgumentParser()
    p.add_argument("--inference_config"); p.add_argument("--result_dir")
    p.add_argument("--version"); p.add_argument("--use_float16", action="store_true")
    args, _ = p.parse_known_args()
    assert args.version == "v15", "wrapper must ask for v1.5"
    cfg = {}
    for line in Path(args.inference_config).read_text().splitlines()[1:]:
        key, _, value = line.strip().partition(": ")
        cfg[key] = json.loads(value)
    mode = os.environ.get("FAKE_MUSETALK", "ok")
    print("loading models...", flush=True)
    if mode == "crash":
        sys.exit(3)
    if mode == "silent_fail":
        print("Error occurred during processing: no face", flush=True)
        sys.exit(0)   # the real script also exits 0 after printing errors
    if mode == "slow":
        time.sleep(60)
    out_dir = Path(args.result_dir) / "v15"
    frames = out_dir / "face_audio"
    frames.mkdir(parents=True)
    for i in range(5):
        (frames / f"{i:08d}.png").write_bytes(b"png")
    shutil.copyfile(cfg["video_path"], out_dir / cfg["result_name"])
    Path(args.result_dir, "argv.json").write_text(json.dumps(sys.argv))
    """
)


@pytest.fixture
def media(tmp_path: Path) -> tuple[Path, Path]:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg not installed")
    video, audio = tmp_path / "crop.mp4", tmp_path / "cond.wav"
    run = ["ffmpeg", "-hide_banner", "-v", "error", "-y"]
    subprocess.run([*run, "-f", "lavfi", "-i", "testsrc2=size=128x128:rate=25", "-t", "1",
                    "-pix_fmt", "yuv420p", str(video)], check=True)  # fmt: skip
    subprocess.run([*run, "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=16000", "-t", "1",
                    str(audio)], check=True)  # fmt: skip
    return video, audio


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "MuseTalk"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "__init__.py").write_text("")
    (root / "scripts" / "inference.py").write_text(FAKE_INFERENCE)
    for weight in REQUIRED_WEIGHTS:
        path = root / "models" / weight
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"w")
    return root


def make_request(media: tuple[Path, Path], tmp_path: Path, **params: object) -> GenerationRequest:
    video, audio = media
    return GenerationRequest(
        face_video=video, audio=audio, output_dir=tmp_path / "out",
        params={"vocal_isolation": False, **params},
    )  # fmt: skip


def loaded(repo: Path) -> MuseTalkAdapter:
    adapter = MuseTalkAdapter(repo_dir=repo, python=Path(sys.executable))
    adapter.load(GPU, None)
    return adapter


def test_registered_and_needs_a_gpu() -> None:
    adapter = default_registry().create("musetalk")
    caps = adapter.capabilities()
    assert (caps.name, caps.version, caps.requires_gpu) == ("musetalk", "1.5", True)
    cpu = DeviceInfo(kind="cpu", name="cpu")
    assert default_registry().supported_on(cpu, ["musetalk"]) == []


def test_load_reports_missing_weights(repo: Path) -> None:
    (repo / "models" / "musetalkV15" / "unet.pth").unlink()
    with pytest.raises(AdapterError, match=r"musetalkV15/unet\.pth"):
        MuseTalkAdapter(repo_dir=repo, python=Path(sys.executable)).load(GPU, None)


def test_load_reports_missing_checkout(tmp_path: Path) -> None:
    with pytest.raises(AdapterError, match="checkout not found"):
        MuseTalkAdapter(repo_dir=tmp_path / "nope", python=Path(sys.executable)).load(GPU, None)


def test_generate_runs_v15_and_returns_video_only(
    repo: Path, media: tuple[Path, Path], tmp_path: Path
) -> None:
    seen: list[tuple[float, str]] = []
    result = loaded(repo).generate(
        make_request(media, tmp_path), lambda p, s: seen.append((p, s)), lambda: False
    )
    assert result.output_video.is_file()
    assert result.frames == 25
    probe_cmd = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0"]
    probe = subprocess.run(
        [*probe_cmd, str(result.output_video)], capture_output=True, text=True, check=True
    ).stdout.split()
    assert probe == ["video"]  # audio is stripped; the backend muxes the original song
    argv = (tmp_path / "out" / "musetalk" / "results" / "argv.json").read_text()
    for flag in ("--unet_config", "musetalkV15/musetalk.json", "--use_float16", "--whisper_dir"):
        assert flag in argv
    assert seen[-1] == (1.0, "generated")
    assert [p for p, _ in seen] == sorted(p for p, _ in seen)


def test_silent_failure_is_detected(
    repo: Path, media: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_MUSETALK", "silent_fail")
    with pytest.raises(AdapterError, match="produced no video"):
        loaded(repo).generate(make_request(media, tmp_path), lambda p, s: None, lambda: False)


def test_crash_is_reported(
    repo: Path, media: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_MUSETALK", "crash")
    with pytest.raises(AdapterError, match="exited with code 3"):
        loaded(repo).generate(make_request(media, tmp_path), lambda p, s: None, lambda: False)


def test_cancel_stops_the_subprocess(
    repo: Path, media: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_MUSETALK", "slow")
    cancel = threading.Event()
    threading.Timer(1.5, cancel.set).start()
    with pytest.raises(GenerationCancelledError):
        loaded(repo).generate(make_request(media, tmp_path), lambda p, s: None, cancel.is_set)


def test_failed_vocal_isolation_falls_back_to_full_song(
    repo: Path, media: tuple[Path, Path], tmp_path: Path
) -> None:
    # Demucs is not installed in the test environment, so isolation fails gracefully.
    result = loaded(repo).generate(
        make_request(media, tmp_path, vocal_isolation=True), lambda p, s: None, lambda: False
    )
    assert any("vocal isolation failed" in w for w in result.warnings)


@pytest.mark.parametrize(
    "params",
    [{"batch_size": 0}, {"extra_margin": 500}, {"parsing_mode": "bad"}, {"batch_size": "x"}],
)
def test_rejects_bad_parameters(
    repo: Path, media: tuple[Path, Path], tmp_path: Path, params: dict[str, object]
) -> None:
    with pytest.raises(InvalidGenerationInputError):
        loaded(repo).generate(
            make_request(media, tmp_path, **params), lambda p, s: None, lambda: False
        )


def test_working_path_with_spaces_is_refused(
    repo: Path, media: tuple[Path, Path], tmp_path: Path
) -> None:
    request = make_request(media, tmp_path)
    spaced = GenerationRequest(
        request.face_video, request.audio, tmp_path / "with space", params=request.params
    )
    with pytest.raises(AdapterError, match="spaces"):
        loaded(repo).generate(spaced, lambda p, s: None, lambda: False)
