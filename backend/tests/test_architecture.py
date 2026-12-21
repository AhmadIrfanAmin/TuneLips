"""Guards for architecture rules: the backend must stay light and model-independent."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import tomllib
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]
FORBIDDEN_MODULES = ("torch", "torchvision", "torchaudio", "cv2", "tensorflow", "lipsync_ai")


def test_backend_import_does_not_load_ml_frameworks() -> None:
    code = (
        "import sys, app.main, app.db.models, app.api.v1.router; "
        f"print(','.join(m for m in {FORBIDDEN_MODULES!r} if m in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == ""


def test_backend_dependencies_exclude_ml_frameworks() -> None:
    project = tomllib.loads((BACKEND_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    deps = project["project"]["dependencies"]
    for extra in project["project"]["optional-dependencies"].values():
        deps = [*deps, *extra]
    names = {dep.split(">")[0].split("[")[0].split("=")[0].strip().lower() for dep in deps}
    assert not names & {"torch", "torchvision", "torchaudio", "opencv-python", "lipsync-ai"}


def test_access_log_omits_query_strings(
    make_settings: Callable[..., Settings], capfd: pytest.CaptureFixture[str]
) -> None:
    app = create_app(make_settings())
    with TestClient(app) as client:
        client.get("/api/v1/health", params={"sig": "super-secret-signature"})
    out, _ = capfd.readouterr()
    assert '"path": "/api/v1/health"' in out
    assert "super-secret-signature" not in out
