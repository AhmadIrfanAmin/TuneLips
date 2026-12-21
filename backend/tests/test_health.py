from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.media.tools import tool_available
from app.services import health as health_service

SettingsFactory = Callable[..., Settings]


@pytest.fixture
def tools_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health_service, "tool_available", lambda binary: True)


def test_liveness(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0", "environment": "test"}
    assert len(response.headers["X-Request-ID"]) == 32


def test_valid_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "abc-12345678"})
    assert response.headers["X-Request-ID"] == "abc-12345678"


def test_malformed_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert response.headers["X-Request-ID"] != "bad id\nwith newline"


@pytest.mark.usefixtures("tools_ok")
def test_readiness_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "checks": {"database": "ok", "storage": "ok", "ffmpeg": "ok", "ffprobe": "ok"},
    }


@pytest.mark.usefixtures("tools_ok")
def test_readiness_reports_database_failure_without_leaking_paths(
    tmp_path: Path, make_settings: SettingsFactory
) -> None:
    db_dir = tmp_path / "is-a-directory"
    db_dir.mkdir()
    app = create_app(make_settings(database_url=f"sqlite:///{db_dir}"))
    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["database"] == "fail"
    assert str(tmp_path) not in response.text


def test_readiness_reports_missing_ffmpeg(make_settings: SettingsFactory) -> None:
    settings = make_settings(ffmpeg_binary="definitely-not-ffmpeg-xyz")
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["ffmpeg"] == "fail"


def test_tool_available_false_for_unknown_binary() -> None:
    assert tool_available("definitely-not-a-real-binary-xyz") is False


@pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe not installed")
def test_tool_available_true_for_real_ffprobe() -> None:
    assert tool_available("ffprobe") is True


def test_openapi_docs_available_outside_production(client: TestClient) -> None:
    assert client.get("/api/v1/openapi.json").status_code == 200


def test_openapi_docs_disabled_in_production(make_settings: SettingsFactory) -> None:
    settings = make_settings(environment="production", api_token="x" * 40)
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/openapi.json").status_code == 404
        assert client.get("/api/docs").status_code == 404
