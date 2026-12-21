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
