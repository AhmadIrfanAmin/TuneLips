"""Upload validation, job lifecycle rules, ownership, and file links."""

from __future__ import annotations

import io
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.models import FaceTrack, Job
from app.domain.jobs import JobStatus
from app.services.file_urls import user_media_url


@pytest.fixture
def small_app(
    make_settings: Callable[..., Settings], app_factory: Callable[[Settings], FastAPI]
) -> FastAPI:
    return app_factory(
        make_settings(
            public_base_url="http://testserver",
            max_video_bytes=200_000,
            max_audio_bytes=2_000_000,
            max_media_duration_seconds=5,
            enabled_models=["mock", "musetalk"],
            default_model="mock",
        )
    )


def upload(client: TestClient, headers: dict[str, str], kind: str, name: str, data: bytes) -> Any:
    return client.post(
        "/api/v1/uploads",
        headers=headers,
        data={"kind": kind},
        files={"file": (name, io.BytesIO(data), "application/octet-stream")},
    )


@pytest.fixture
def uploaded(
    small_app: FastAPI, media: Any, auth_headers: dict[str, str]
) -> tuple[TestClient, str, str]:
    client = TestClient(small_app)
    video = upload(client, auth_headers, "video", "clip.mp4", media.video(seconds=1.0).read_bytes())
    audio = upload(client, auth_headers, "audio", "song.wav", media.audio(seconds=1.5).read_bytes())
    assert video.status_code == 201 and audio.status_code == 201, (video.text, audio.text)
    return client, video.json()["id"], audio.json()["id"]


# --- upload validation -------------------------------------------------------------


def test_upload_requires_auth(small_app: FastAPI) -> None:
    r = upload(TestClient(small_app), {}, "video", "a.mp4", b"x")
    assert r.status_code == 401


@pytest.mark.parametrize(
    ("kind", "name", "data", "status", "code"),
    [
        ("video", "clip.avi", b"\x00" * 32, 415, "unsupported_file_type"),
        ("video", "clip.mp4", b"MZ\x90\x00" + b"\x00" * 32, 415, "unsupported_file_type"),
        (
            "audio",
            "song.mp4",
            b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 20,
            415,
            "unsupported_file_type",
        ),
        ("video", "clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64, 422, "unreadable_media"),
    ],
)
def test_upload_rejects_bad_files(
    small_app: FastAPI,
    auth_headers: dict[str, str],
    kind: str,
    name: str,
    data: bytes,
    status: int,
    code: str,
) -> None:
    r = upload(TestClient(small_app), auth_headers, kind, name, data)
    assert r.status_code == status, r.text
    assert r.json()["code"] == code
    root: Path = small_app.state.settings.storage_root
    assert not [p for p in root.rglob("*") if p.is_file()], "rejected files must not be kept"


def test_upload_rejects_too_long_media(
    small_app: FastAPI, media: Any, auth_headers: dict[str, str]
) -> None:
    r = upload(
        TestClient(small_app),
        auth_headers,
        "audio",
        "long.wav",
        media.audio(seconds=6).read_bytes(),
    )
    assert r.status_code == 422 and r.json()["code"] == "media_too_long"


def test_upload_rejects_wrong_kind_content(
    small_app: FastAPI, media: Any, auth_headers: dict[str, str]
) -> None:
    r = upload(
        TestClient(small_app),
        auth_headers,
        "audio",
        "song.wav",
        b"RIFF\x00\x00\x00\x00WAVE" + b"\x00" * 40,
    )
    assert r.status_code == 422


def test_upload_rejects_oversized_file_from_header(
    small_app: FastAPI, auth_headers: dict[str, str]
) -> None:
    r = upload(TestClient(small_app), auth_headers, "video", "big.mp4", b"\x00" * 2_200_000)
    assert r.status_code == 413 and r.json()["code"] == "file_too_large"


def test_upload_size_limit_per_kind(small_app: FastAPI, auth_headers: dict[str, str]) -> None:
    # Under the request limit (audio's 2 MB) but over the video limit (200 KB).
    data = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 300_000
    r = upload(TestClient(small_app), auth_headers, "video", "big.mp4", data)
    assert r.status_code == 413 and r.json()["code"] == "file_too_large"


def test_display_filename_is_sanitised(
    small_app: FastAPI, media: Any, auth_headers: dict[str, str]
) -> None:
    r = upload(
        TestClient(small_app),
        auth_headers,
        "audio",
        "..\\..\\etc\\<song>.wav",
        media.audio().read_bytes(),
    )
    assert r.status_code == 201
    assert r.json()["original_filename"] == "_song_.wav"


# --- jobs --------------------------------------------------------------------------


def test_create_job_rejects_swapped_or_unknown_uploads(
    uploaded: tuple[TestClient, str, str], auth_headers: dict[str, str]
) -> None:
    client, video_id, audio_id = uploaded
    swapped = client.post(
        "/api/v1/jobs", headers=auth_headers, json={"video_id": audio_id, "audio_id": video_id}
    )
    assert swapped.status_code == 404
    unknown = client.post("/api/v1/jobs", headers=auth_headers,
                          json={"video_id": str(uuid.uuid4()), "audio_id": audio_id})  # fmt: skip
    assert unknown.status_code == 404


def test_other_users_cannot_see_a_job(
    uploaded: tuple[TestClient, str, str], auth_headers: dict[str, str], small_app: FastAPI
) -> None:
    client, video_id, audio_id = uploaded
    job_id = client.post(
        "/api/v1/jobs", headers=auth_headers, json={"video_id": video_id, "audio_id": audio_id}
    ).json()["id"]
    with small_app.state.session_factory() as db:
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        from app.db.models import User

        other = User(display_name="Someone else")
        db.add(other)
        db.flush()
        job.owner_id = other.id
        db.commit()
    assert client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).status_code == 404
    assert client.delete(f"/api/v1/jobs/{job_id}", headers=auth_headers).status_code == 404
    assert client.get("/api/v1/jobs", headers=auth_headers).json()["total"] == 0


def test_start_requires_face_selection_state(
    uploaded: tuple[TestClient, str, str], auth_headers: dict[str, str]
) -> None:
    client, video_id, audio_id = uploaded
    job_id = client.post(
        "/api/v1/jobs", headers=auth_headers, json={"video_id": video_id, "audio_id": audio_id}
    ).json()["id"]
    r = client.post(
        f"/api/v1/jobs/{job_id}/start", headers=auth_headers, json={"track_id": str(uuid.uuid4())}
    )
    assert r.status_code == 409


def _force_face_selection(app: FastAPI, job_id: str) -> str:
    with app.state.session_factory() as db:
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        job.status = JobStatus.AWAITING_FACE_SELECTION
        track = FaceTrack(job_id=job.id, track_index=0, bbox={}, segments=[[0, 1]])
        db.add(track)
        db.commit()
        return str(track.id)


def test_start_validates_track_and_model(
    uploaded: tuple[TestClient, str, str], auth_headers: dict[str, str], small_app: FastAPI
) -> None:
    client, video_id, audio_id = uploaded
    job_id = client.post(
        "/api/v1/jobs", headers=auth_headers, json={"video_id": video_id, "audio_id": audio_id}
    ).json()["id"]
    track_id = _force_face_selection(small_app, job_id)
    bad_face = client.post(
        f"/api/v1/jobs/{job_id}/start", headers=auth_headers, json={"track_id": str(uuid.uuid4())}
    )
    assert bad_face.status_code == 400 and bad_face.json()["code"] == "unknown_face"
    bad_model = client.post(f"/api/v1/jobs/{job_id}/start", headers=auth_headers,
                            json={"track_id": track_id, "model_name": "latentsync"})  # fmt: skip
    assert bad_model.status_code == 400 and bad_model.json()["code"] == "unknown_model"
    ok = client.post(f"/api/v1/jobs/{job_id}/start", headers=auth_headers,
                     json={"track_id": track_id, "model_name": "musetalk"})  # fmt: skip
    assert ok.status_code == 200
    assert ok.json()["status"] == "preprocessing" and ok.json()["model_version"] == "1.5"


def test_cancel_then_cannot_cancel_or_retry_again(
    uploaded: tuple[TestClient, str, str], auth_headers: dict[str, str]
) -> None:
    client, video_id, audio_id = uploaded
    job_id = client.post(
        "/api/v1/jobs", headers=auth_headers, json={"video_id": video_id, "audio_id": audio_id}
    ).json()["id"]
    r = client.post(f"/api/v1/jobs/{job_id}/cancel", headers=auth_headers)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.post(f"/api/v1/jobs/{job_id}/cancel", headers=auth_headers).status_code == 409
    assert client.post(f"/api/v1/jobs/{job_id}/retry", headers=auth_headers).status_code == 409


def test_uploads_in_use_cannot_be_deleted(
    uploaded: tuple[TestClient, str, str], auth_headers: dict[str, str]
) -> None:
    client, video_id, audio_id = uploaded
    job_id = client.post(
        "/api/v1/jobs", headers=auth_headers, json={"video_id": video_id, "audio_id": audio_id}
    ).json()["id"]
    assert client.delete(f"/api/v1/uploads/{video_id}", headers=auth_headers).status_code == 409
    client.post(f"/api/v1/jobs/{job_id}/cancel", headers=auth_headers)
    assert client.delete(f"/api/v1/uploads/{video_id}", headers=auth_headers).status_code == 204


# --- signed file links -------------------------------------------------------------


def test_media_links_need_a_valid_token(
    uploaded: tuple[TestClient, str, str], small_app: FastAPI
) -> None:
    client, video_id, _ = uploaded
    settings: Settings = small_app.state.settings
    good = user_media_url(settings, uuid.UUID(video_id)).removeprefix("http://testserver")
    assert client.get(good).status_code == 200
    assert client.get(f"/api/v1/media/{video_id}").status_code == 403
    assert client.get(f"/api/v1/media/{video_id}?token=forged.token").status_code == 403
    # A valid token for one file cannot open another.
    other = uuid.uuid4()
    swapped = good.replace(video_id, str(other))
    assert client.get(swapped).status_code == 404


def test_media_links_are_stable_between_polls(small_app: FastAPI) -> None:
    """Same URL on repeated job polls, so the browser can cache thumbnails."""
    settings: Settings = small_app.state.settings
    media_id = uuid.uuid4()
    assert user_media_url(settings, media_id) == user_media_url(settings, media_id)
    assert user_media_url(settings, media_id) != user_media_url(settings, media_id, download=True)
