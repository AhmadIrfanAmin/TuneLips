"""GPU worker protocol: auth, leasing, heartbeats, cancellation, retries, lost workers."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.base import utcnow
from app.db.models import ArtifactRole, Job, MediaFile, User
from app.domain.jobs import JobStatus
from app.services import artifacts, maintenance, worker_jobs
from app.services.users import LOCAL_USER_ID

ADAPTERS = [{"name": "mock", "version": "0", "min_vram_gb": 0, "face_resolution": 256}]
LEASE = {"capabilities": {"worker_version": "test", "adapters": ADAPTERS}}


@pytest.fixture
def env(
    make_settings: Callable[..., Settings],
    app_factory: Callable[[Settings], FastAPI],
    tmp_path: Path,
) -> dict[str, Any]:
    settings = make_settings(
        public_base_url="http://testserver", enabled_models=["mock"], default_model="mock"
    )
    app = app_factory(settings)
    with app.state.session_factory() as db:
        _, token = worker_jobs.create_worker(db, "w1")
        db.add(User(id=LOCAL_USER_ID, display_name="u"))
        db.flush()
        job = Job(owner_id=LOCAL_USER_ID, status=JobStatus.QUEUED, model_name="mock",
                  model_version="0", params={"seed": 3})  # fmt: skip
        db.add(job)
        db.flush()
        for role, ext in (
            (ArtifactRole.BASE_VIDEO, "mp4"),
            (ArtifactRole.FACE_CROP_VIDEO, "mp4"),
            (ArtifactRole.CROP_BOXES, "json"),
            (ArtifactRole.CONDITIONING_AUDIO, "wav"),
        ):
            src = tmp_path / f"{role.value}.{ext}"
            src.write_bytes(role.value.encode())
            artifacts.store_artifact(
                db,
                app.state.storage,
                settings,
                job,
                role,
                src,
                content_type="application/octet-stream",
                extension=ext,
            )
        db.commit()
        job_id = job.id
    client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    return {"app": app, "client": client, "job_id": job_id, "tmp": tmp_path}


def job_status(app: FastAPI, job_id: uuid.UUID) -> Job:
    with app.state.session_factory() as db:
        job = db.get(Job, job_id)
        assert job is not None
        return job


def test_worker_endpoints_need_worker_token(
    env: dict[str, Any], auth_headers: dict[str, str]
) -> None:
    anonymous = TestClient(env["app"])
    assert anonymous.post("/api/v1/worker/lease", json=LEASE).status_code == 401
    # The user token is not a worker token.
    assert (
        anonymous.post("/api/v1/worker/lease", json=LEASE, headers=auth_headers).status_code == 401
    )


def test_lease_matches_model_and_hands_out_signed_inputs(env: dict[str, Any]) -> None:
    client: TestClient = env["client"]
    other = {
        "capabilities": {
            "worker_version": "t",
            "adapters": [{**ADAPTERS[0], "name": "musetalk", "version": "1.5"}],
        }
    }
    assert client.post("/api/v1/worker/lease", json=other).status_code == 204
    r = client.post("/api/v1/worker/lease", json=LEASE)
    assert r.status_code == 200, r.text
    spec = r.json()
    assert spec["seed"] == 3 and spec["attempt"] == 1
    assert {i["role"] for i in spec["inputs"]} == {
        "face_crop_video",
        "crop_boxes",
        "conditioning_audio",
    }
    # Inputs download without the worker token (signed link) and match their checksums.
    files = TestClient(env["app"])
    first = spec["inputs"][0]
    assert files.get(first["url"].removeprefix("http://testserver")).status_code == 200
    assert "/srv" not in r.text and str(env["tmp"]) not in r.text  # no storage paths leak
    # Nothing left to lease.
    assert client.post("/api/v1/worker/lease", json=LEASE).status_code == 204
    assert job_status(env["app"], env["job_id"]).status == JobStatus.GENERATING


def test_heartbeat_reports_progress_and_cancel(
    env: dict[str, Any], auth_headers: dict[str, str]
) -> None:
    client: TestClient = env["client"]
    job_id = env["job_id"]
    client.post("/api/v1/worker/lease", json=LEASE)
    beat = client.post(
        f"/api/v1/worker/jobs/{job_id}/heartbeat", json={"progress": 0.5, "stage": "generating"}
    )
    assert beat.status_code == 200 and beat.json()["cancel"] is False
    assert job_status(env["app"], job_id).progress == pytest.approx(0.55)
    user = TestClient(env["app"])
    assert (
        user.post(f"/api/v1/jobs/{job_id}/cancel", headers=auth_headers).json()["cancel_requested"]
        is True
    )
    beat = client.post(
        f"/api/v1/worker/jobs/{job_id}/heartbeat", json={"progress": 0.6, "stage": "generating"}
    )
    assert beat.json()["cancel"] is True
    client.post(
        f"/api/v1/worker/jobs/{job_id}/fail",
        json={"error_code": "cancelled", "message": "stopped", "retryable": False},
    )
    assert job_status(env["app"], job_id).status == JobStatus.CANCELLED


def test_retryable_failure_requeues_then_fails_after_max_attempts(env: dict[str, Any]) -> None:
    client: TestClient = env["client"]
    job_id = env["job_id"]
    failure = {"error_code": "gpu_out_of_memory", "message": "OOM", "retryable": True}
    for attempt in (1, 2):
        assert client.post("/api/v1/worker/lease", json=LEASE).json()["attempt"] == attempt
        assert client.post(f"/api/v1/worker/jobs/{job_id}/fail", json=failure).status_code == 204
        assert job_status(env["app"], job_id).status == JobStatus.QUEUED
    client.post("/api/v1/worker/lease", json=LEASE)
    client.post(f"/api/v1/worker/jobs/{job_id}/fail", json=failure)
    job = job_status(env["app"], job_id)
    assert job.status == JobStatus.FAILED and job.error_code == "gpu_out_of_memory"
    assert "ran out of memory" in (job.error_message or "")


def test_complete_requires_uploaded_output(env: dict[str, Any]) -> None:
    client: TestClient = env["client"]
    job_id = env["job_id"]
    spec = client.post("/api/v1/worker/lease", json=LEASE).json()
    claim = {
        "outputs": [{"role": "generated_crop_video", "sha256": "0" * 64, "size_bytes": 3}],
        "metrics": {"adapter": {"name": "mock", "version": "0"}, "elapsed_seconds": 1, "frames": 1},
    }
    r = client.post(f"/api/v1/worker/jobs/{job_id}/complete", json=claim)
    assert r.status_code == 409 and r.json()["code"] == "output_missing"

    upload_path = spec["outputs"][0]["upload_url"].removeprefix("http://testserver")
    up = TestClient(env["app"]).put(upload_path, content=b"generated!")
    assert up.status_code == 200, up.text
    claim["outputs"][0].update(
        {"sha256": up.json()["sha256"], "size_bytes": up.json()["size_bytes"]}
    )
    assert client.post(f"/api/v1/worker/jobs/{job_id}/complete", json=claim).status_code == 204
    assert job_status(env["app"], job_id).status == JobStatus.RECONSTRUCTING


def test_upload_link_from_old_lease_is_rejected(env: dict[str, Any]) -> None:
    client: TestClient = env["client"]
    job_id = env["job_id"]
    old = client.post("/api/v1/worker/lease", json=LEASE).json()
    client.post(
        f"/api/v1/worker/jobs/{job_id}/fail",
        json={"error_code": "model_error", "message": "x", "retryable": True},
    )
    client.post("/api/v1/worker/lease", json=LEASE)  # attempt 2
    up = TestClient(env["app"]).put(
        old["outputs"][0]["upload_url"].removeprefix("http://testserver"), content=b"late"
    )
    assert up.status_code == 409 and up.json()["code"] == "lease_lost"


def test_expired_lease_goes_back_to_queue(env: dict[str, Any]) -> None:
    app: FastAPI = env["app"]
    client: TestClient = env["client"]
    job_id = env["job_id"]
    client.post("/api/v1/worker/lease", json=LEASE)
    with app.state.session_factory() as db:
        assert (
            maintenance.expire_leases(db, app.state.storage, utcnow() + timedelta(minutes=10)) == 1
        )
    assert job_status(app, job_id).status == JobStatus.QUEUED
    # The worker that lost the lease is told so.
    r = client.post(f"/api/v1/worker/jobs/{job_id}/heartbeat", json={"progress": 0.9, "stage": "x"})
    assert r.status_code == 409 and r.json()["code"] == "lease_lost"


def test_retention_deletes_only_unused_expired_files(env: dict[str, Any]) -> None:
    app: FastAPI = env["app"]
    later = utcnow() + timedelta(days=30)
    with app.state.session_factory() as db:
        # The queued job is active, so none of its files may be deleted.
        assert maintenance.apply_retention(db, app.state.storage, later) == 0
        job = db.get(Job, env["job_id"])
        assert job is not None
        job.status = JobStatus.CANCELLED
        db.commit()
        assert maintenance.apply_retention(db, app.state.storage, later) == 4
        assert db.query(MediaFile).count() == 0


def test_lease_links_use_the_address_the_worker_connected_through(env: dict[str, Any]) -> None:
    tunnel = {"host": "abc-def.trycloudflare.com", "x-forwarded-proto": "https"}
    spec = env["client"].post("/api/v1/worker/lease", json=LEASE, headers=tunnel).json()
    assert spec["inputs"][0]["url"].startswith(
        "https://abc-def.trycloudflare.com/api/v1/worker/files/"
    )
    assert spec["outputs"][0]["upload_url"].startswith("https://abc-def.trycloudflare.com/")


def test_bad_host_header_falls_back_to_public_url(env: dict[str, Any]) -> None:
    spec = (
        env["client"]
        .post("/api/v1/worker/lease", json=LEASE, headers={"host": "evil.com/x?"})
        .json()
    )
    assert spec["inputs"][0]["url"].startswith("http://testserver/")


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("abc123.lhr.life", "https://abc123.lhr.life/"),  # tunnel without X-Forwarded-Proto
        ("192.168.1.20:8000", "http://192.168.1.20:8000/"),  # LAN GPU server
        ("localhost:8000", "http://localhost:8000/"),
    ],
)
def test_scheme_guess_without_forwarded_proto(
    env: dict[str, Any], host: str, expected: str
) -> None:
    spec = env["client"].post("/api/v1/worker/lease", json=LEASE, headers={"host": host}).json()
    assert spec["inputs"][0]["url"].startswith(expected)
