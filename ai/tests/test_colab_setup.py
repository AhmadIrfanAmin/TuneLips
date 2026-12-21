"""Weight download verification (with a fake Hugging Face API, no network)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from lipsync_ai.colab import setup_musetalk as setup

CONTENT = b"pretend-weights"


def install_fake_hf(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, published_sha: str
) -> list[str]:
    downloads: list[str] = []

    class HfApi:
        def model_info(self, repo: str, files_metadata: bool = False) -> Any:
            assert files_metadata
            sibling = SimpleNamespace(
                rfilename="weights.bin",
                size=len(CONTENT),
                lfs=SimpleNamespace(sha256=published_sha),
            )
            return SimpleNamespace(sha="abc123", siblings=[sibling])

    def hf_hub_download(repo: str, filename: str, revision: str) -> str:
        downloads.append(f"{repo}/{filename}@{revision}")
        path = tmp_path / "hf-cache" / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(CONTENT)
        return str(path)

    monkeypatch.setitem(
        sys.modules,
        "huggingface_hub",
        SimpleNamespace(HfApi=HfApi, hf_hub_download=hf_hub_download),
    )
    monkeypatch.setattr(
        setup, "HF_FILES", (setup.HfFile("org/model", "weights.bin", "m/weights.bin", "MIT"),)
    )
    monkeypatch.setattr(setup, "URL_FILES", ())
    monkeypatch.setattr(setup, "GDRIVE_FILES", ())
    return downloads


def test_verified_download_is_recorded_and_not_repeated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    good = hashlib.sha256(CONTENT).hexdigest()
    downloads = install_fake_hf(monkeypatch, tmp_path, good)
    manifest_path = tmp_path / "cache" / "manifest.json"
    manifest_path.parent.mkdir()
    setup.download_weights(tmp_path / "cache", manifest_path)
    setup.download_weights(tmp_path / "cache", manifest_path)  # second run: cached
    assert downloads == ["org/model/weights.bin@abc123"]
    entry = json.loads(manifest_path.read_text())["m/weights.bin"]
    assert entry["sha256"] == good and entry["verified"] == "huggingface sha256"
    assert entry["revision"] == "abc123"


def test_tampered_download_is_rejected_and_deleted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    install_fake_hf(monkeypatch, tmp_path, "0" * 64)
    (tmp_path / "cache").mkdir()
    with pytest.raises(SystemExit, match="checksum mismatch"):
        setup.download_weights(tmp_path / "cache", tmp_path / "cache" / "manifest.json")
    assert not (tmp_path / "cache" / "models" / "m" / "weights.bin").exists()


def test_no_gpu_gives_clear_instructions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(setup.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="T4 GPU"):
        setup.check_gpu()


def test_models_are_linked_into_the_checkout(tmp_path: Path) -> None:
    (tmp_path / "cache" / "models").mkdir(parents=True)
    repo = tmp_path / "MuseTalk"
    (repo / "models").mkdir(parents=True)
    setup.link_models(tmp_path / "cache", repo)
    assert (repo / "models").is_symlink()
    assert (repo / "models").resolve() == (tmp_path / "cache" / "models").resolve()


def test_unfinished_environment_is_rebuilt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env = tmp_path / "musetalk-env"
    (env / "bin").mkdir(parents=True)
    (env / "leftover.txt").write_text("from a failed run")
    commands: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> None:
        commands.append(command)
        if command[:2] == ["uv", "venv"]:
            assert not env.exists(), "the old environment must be removed first"
            (env / "bin").mkdir(parents=True)

    monkeypatch.setattr(setup, "run", fake_run)
    setup.create_env(env, tmp_path)
    assert not (env / "leftover.txt").exists()
    assert (env / ".lipsync-ready").is_file()
    assert any(c[:2] == ["uv", "venv"] for c in commands)


def test_finished_environment_is_reused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env = tmp_path / "musetalk-env"
    env.mkdir()
    (env / ".lipsync-ready").write_text("ok")
    monkeypatch.setattr(setup, "run", lambda *a, **k: pytest.fail("must not reinstall"))
    assert setup.create_env(env, tmp_path) == env / "bin" / "python"


def test_mmpose_is_installed_without_chumpy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env = tmp_path / "musetalk-env"
    commands: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> None:
        commands.append(command)
        if command[:2] == ["uv", "venv"]:
            (env / "bin").mkdir(parents=True)

    monkeypatch.setattr(setup, "run", fake_run)
    setup.create_env(env, tmp_path)
    flat = [" ".join(c) for c in commands]
    mmpose = next(c for c in flat if "mmpose==1.1.0" in c)
    assert "--no-deps" in mmpose and "mim install" not in mmpose
    assert not any("chumpy" in c for c in flat)
    assert (env / "constraints.txt").read_text().strip() == "numpy==1.23.5"
    assert all("-c" in c for c in flat if "demucs" in c or "xtcocotools" in c)
