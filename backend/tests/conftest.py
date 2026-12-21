from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db import models as _models  # noqa: F401  (registers tables)
from app.db.base import Base
from app.main import create_app

TEST_TOKEN = "test-token-0123456789abcdef0123456789"

SettingsFactory = Callable[..., Settings]


@pytest.fixture
def api_token() -> str:
    return TEST_TOKEN


@pytest.fixture
def make_settings(tmp_path: Path) -> SettingsFactory:
    """Build isolated test settings (temp database and storage) with optional overrides."""

    def factory(**overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "environment": "test",
            "api_token": TEST_TOKEN,
            "signing_secret": "test-signing-secret-0123456789abcdef",
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "storage_root": tmp_path / "storage",
            "scratch_root": tmp_path / "scratch",
            "log_json": True,
        }
        values.update(overrides)
        return Settings(_env_file=None, **values)

    return factory


@pytest.fixture
def settings(make_settings: SettingsFactory) -> Settings:
    return make_settings()


def build_app(settings: Settings) -> FastAPI:
    """An app with an empty schema (migrations are tested separately in test_database.py)."""
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    return app


@pytest.fixture
def app_factory() -> Callable[[Settings], FastAPI]:
    return build_app


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return build_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def auth_headers(api_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_token}"}


# --- media generated with ffmpeg at test time (no media files are committed) --------


class MediaMaker:
    """Creates tiny synthetic video/audio files. Skips the test if ffmpeg is missing."""

    def __init__(self, folder: Path) -> None:
        if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
            pytest.skip("ffmpeg/ffprobe not installed")
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def _run(self, *args: str) -> None:
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-v", "error", "-y", *args],
            check=True,
            timeout=60,
        )

    def video(
        self, name: str = "video.mp4", *, seconds: float = 3.0, size: str = "320x240", fps: int = 15
    ) -> Path:
        path = self.folder / name
        self._run(
            "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}",
            "-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path),
        )  # fmt: skip
        return path

    def audio(self, name: str = "song.wav", *, seconds: float = 2.5) -> Path:
        path = self.folder / name
        self._run(
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
            "-t", str(seconds), str(path),
        )  # fmt: skip
        return path


@pytest.fixture
def media(tmp_path: Path) -> MediaMaker:
    return MediaMaker(tmp_path / "media")
