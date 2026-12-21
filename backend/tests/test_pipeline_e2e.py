"""End to end: upload -> detect faces -> select -> prepare -> GPU worker (mock, over HTTP)
-> reconstruct -> play/download -> delete. Uses real ffmpeg on generated media."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.models import MediaFile
from app.domain.jobs import JobStatus
from app.media.faces import PixelBox
from app.services import worker_jobs
from app.workers import pipeline
from app.workers.context import TaskContext
from app.workers.cpu import CpuWorker
from lipsync_ai.adapters.base import AdapterCapabilities
from lipsync_ai.adapters.mock import MockAdapter
from lipsync_ai.common.device import CPU_DEVICE
from lipsync_ai.worker.client import BackendClient
from lipsync_ai.worker.runner import Worker


class FixedFaceDetector:
    """Pretends there is one face in the middle of every frame."""

    def detect(self, frame: Any) -> list[PixelBox]:
        height, width = frame.shape[:2]
        return [(width * 0.4, height * 0.3, width * 0.2, height * 0.3, 0.95)]


class FastMock(MockAdapter):
    def capabilities(self) -> AdapterCapabilities:
        return replace(super().capabilities(), default_params={"steps": 2, "step_delay": 0})


@pytest.fixture
def pipeline_app(
    make_settings: Callable[..., Settings], app_factory: Callable[[Settings], FastAPI]
) -> FastAPI:
    settings = make_settings(
        public_base_url="http://testserver",
        enabled_models=["mock", "musetalk"],
        default_model="mock",
        processing_fps=10,
    )
    return app_factory(settings)


def path_of(url: str) -> str:
    return url.removeprefix("http://testserver")


def cpu_worker(app: FastAPI) -> CpuWorker:
    steps: dict[JobStatus, Callable[[TaskContext], None]] = {
        JobStatus.VALIDATING: lambda ctx: pipeline.detect(ctx, FixedFaceDetector()),
        JobStatus.PREPROCESSING: pipeline.prepare,
        JobStatus.RECONSTRUCTING: pipeline.reconstruct,
    }
    return CpuWorker(app.state.settings, app.state.session_factory, app.state.storage, steps)


def ffprobe_json(path: Path) -> dict[str, Any]:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        check=True,
    ).stdout
    return dict(json.loads(out))


def test_full_pipeline(
    pipeline_app: FastAPI, media: Any, auth_headers: dict[str, str], tmp_path: Path
) -> None:
    video = media.video(seconds=4.0)
    song = media.audio(seconds=2.5)
    with TestClient(pipeline_app) as client:
        # 1. Upload both files.
        with video.open("rb") as fh:
            r = client.post("/api/v1/uploads", headers=auth_headers, data={"kind": "video"},
                            files={"file": ("my clip.mp4", fh, "video/mp4")})  # fmt: skip
        assert r.status_code == 201, r.text
        uploaded_video = r.json()
        assert uploaded_video["width"] == 320 and uploaded_video[
            "duration_seconds"
        ] == pytest.approx(4.0, abs=0.1)
        with song.open("rb") as fh:
            r = client.post("/api/v1/uploads", headers=auth_headers, data={"kind": "audio"},
                            files={"file": ("song.wav", fh, "audio/wav")})  # fmt: skip
        assert r.status_code == 201, r.text
        audio_id = r.json()["id"]

        # 2. Create the job; the CPU worker detects faces.
        r = client.post("/api/v1/jobs", headers=auth_headers,
                        json={"video_id": uploaded_video["id"], "audio_id": audio_id})  # fmt: skip
        assert r.status_code == 201, r.text
        job_id = r.json()["id"]
        assert r.json()["status"] == "validating"

        worker = cpu_worker(pipeline_app)
        assert worker.run_once() is True
        job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
        assert job["status"] == "awaiting_face_selection", job
        assert len(job["faces"]) == 1
        face = job["faces"][0]
        assert job["selected_track_id"] == face["id"]  # a single face is pre-selected
        assert job["plan"]["video_looped"] is False
        assert "longer than the song" in job["plan"]["warnings"][0]
        thumb = client.get(path_of(face["thumbnail_url"]))
        assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"

        # 3. Start: preprocessing builds the crop video and conditioning audio.
        r = client.post(f"/api/v1/jobs/{job_id}/start", headers=auth_headers,
                        json={"track_id": face["id"], "model_name": "mock"})  # fmt: skip
        assert r.status_code == 200, r.text
        assert worker.run_once() is True
        assert (
            client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()["status"] == "queued"
        )

        # 4. The GPU worker (mock adapter) leases the job over HTTP and uploads a result.
        with pipeline_app.state.session_factory() as db:
            _, token = worker_jobs.create_worker(db, "test-gpu")
        api = TestClient(pipeline_app, headers={"Authorization": f"Bearer {token}"})
        files = TestClient(pipeline_app)
        gpu = Worker(BackendClient("http://testserver", token, http=api, files_http=files),
                     [FastMock()], CPU_DEVICE, scratch_root=tmp_path)  # fmt: skip
        assert gpu.run_once() is True
        job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
        assert job["status"] == "reconstructing", job

        # 5. Reconstruction: composite + original song -> output.
        assert worker.run_once() is True
        job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
        assert job["status"] == "completed", job
        assert job["progress"] == 1.0
        output = job["output"]

        r = client.get(path_of(output["url"]))
        assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
        result_file = tmp_path / "result.mp4"
        result_file.write_bytes(r.content)
        info = ffprobe_json(result_file)
        kinds = {s["codec_type"] for s in info["streams"]}
        assert kinds == {"video", "audio"}
        assert float(info["format"]["duration"]) == pytest.approx(2.5, abs=0.25)  # song length
        assert "synthetic media" in info["format"]["tags"]["comment"]
        video_stream = next(s for s in info["streams"] if s["codec_type"] == "video")
        assert (video_stream["width"], video_stream["height"]) == (320, 240)

        # Seeking in the browser needs Range support.
        ranged = client.get(path_of(output["url"]), headers={"Range": "bytes=0-99"})
        assert ranged.status_code == 206 and len(ranged.content) == 100
        download = client.get(path_of(output["download_url"]))
        assert "attachment" in download.headers["content-disposition"]

        # Intermediate files are gone; only thumbnails and the output remain.
        with pipeline_app.state.session_factory() as db:
            roles = set(db.scalars(select(MediaFile.role).where(MediaFile.job_id.is_not(None))))
        assert roles == {"face_thumbnail", "output_video"}

        # History lists the job.
        history = client.get("/api/v1/jobs", headers=auth_headers).json()
        assert history["total"] == 1 and history["items"][0]["status"] == "completed"

        # 6. Delete removes every file, including the uploads.
        assert client.delete(f"/api/v1/jobs/{job_id}", headers=auth_headers).status_code == 204
        assert client.get(path_of(output["url"])).status_code == 404
        storage_root: Path = pipeline_app.state.settings.storage_root
        assert not [p for p in storage_root.rglob("*") if p.is_file()]


def test_looped_video_when_song_is_longer(
    pipeline_app: FastAPI, media: Any, auth_headers: dict[str, str]
) -> None:
    video = media.video(seconds=1.0)
    song = media.audio(seconds=2.0)
    with TestClient(pipeline_app) as client:
        ids = []
        for kind, path, ctype in (("video", video, "video/mp4"), ("audio", song, "audio/wav")):
            with path.open("rb") as fh:
                r = client.post("/api/v1/uploads", headers=auth_headers, data={"kind": kind},
                                files={"file": (path.name, fh, ctype)})  # fmt: skip
            ids.append(r.json()["id"])
        job_id = client.post(
            "/api/v1/jobs", headers=auth_headers, json={"video_id": ids[0], "audio_id": ids[1]}
        ).json()["id"]
        worker = cpu_worker(pipeline_app)
        worker.run_once()
        job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
        assert job["plan"]["video_looped"] is True
        assert job["plan"]["frame_count"] == 20
        client.post(f"/api/v1/jobs/{job_id}/start", headers=auth_headers,
                    json={"track_id": job["faces"][0]["id"]})  # fmt: skip
        worker.run_once()
        job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
        assert job["status"] == "queued", job


@pytest.mark.parametrize(
    ("size", "expected"),
    [((3840, 2160), (1920, 1080)), ((2160, 3840), (1080, 1920)), ((1280, 720), (1280, 720)),
     ((4000, 1000), (1920, 480)), ((641, 361), (640, 360))],
)  # fmt: skip
def test_processing_size(
    make_settings: Callable[..., Settings], size: tuple[int, int], expected: tuple[int, int]
) -> None:
    assert pipeline.processing_size(*size, make_settings()) == expected


def test_large_video_is_scaled_down(
    make_settings: Callable[..., Settings],
    app_factory: Callable[[Settings], FastAPI],
    media: Any,
    auth_headers: dict[str, str],
    tmp_path: Path,
) -> None:
    app = app_factory(
        make_settings(
            public_base_url="http://testserver",
            enabled_models=["mock"],
            default_model="mock",
            processing_fps=10,
            processing_max_long_side=320,
            processing_max_short_side=180,
        )
    )
    video, song = media.video(seconds=2.0, size="640x360"), media.audio(seconds=1.5)
    with TestClient(app) as client:
        ids = []
        for kind, path in (("video", video), ("audio", song)):
            with path.open("rb") as fh:
                r = client.post(
                    "/api/v1/uploads",
                    headers=auth_headers,
                    data={"kind": kind},
                    files={"file": (path.name, fh, "application/octet-stream")},
                )
            ids.append(r.json()["id"])
        job_id = client.post(
            "/api/v1/jobs", headers=auth_headers, json={"video_id": ids[0], "audio_id": ids[1]}
        ).json()["id"]
        worker = cpu_worker(app)
        worker.run_once()
        job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
        assert any("returned at 320x180" in w for w in job["plan"]["warnings"]), job["plan"]
        client.post(
            f"/api/v1/jobs/{job_id}/start",
            headers=auth_headers,
            json={"track_id": job["faces"][0]["id"]},
        )
        worker.run_once()
        with app.state.session_factory() as db:
            _, token = worker_jobs.create_worker(db, "gpu")
        api = TestClient(app, headers={"Authorization": f"Bearer {token}"})
        gpu = Worker(
            BackendClient("http://testserver", token, http=api, files_http=TestClient(app)),
            [FastMock()],
            CPU_DEVICE,
            scratch_root=tmp_path,
        )
        gpu.run_once()
        worker.run_once()
        job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
        assert job["status"] == "completed", job
        out = tmp_path / "scaled.mp4"
        out.write_bytes(client.get(path_of(job["output"]["url"])).content)
        stream = next(s for s in ffprobe_json(out)["streams"] if s["codec_type"] == "video")
        assert (stream["width"], stream["height"]) == (320, 180)
