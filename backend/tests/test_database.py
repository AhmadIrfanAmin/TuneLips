from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import FaceTrack, Job, JobEvent, MediaFile, MediaKind, User
from app.db.session import create_db_engine
from app.domain.jobs import JobStatus

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config(url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'nested' / 'db.sqlite'}")
    Base.metadata.create_all(engine)
    return engine


def _seed(session: Session) -> Job:
    user = User(display_name="Local user")
    session.add(user)
    session.flush()
    video = MediaFile(
        owner_id=user.id,
        kind=MediaKind.VIDEO,
        storage_key="uploads/video/abc.mp4",
        content_type="video/mp4",
        size_bytes=123,
        sha256="0" * 64,
    )
    session.add(video)
    session.flush()
    job = Job(owner_id=user.id, model_name="musetalk", video_file_id=video.id)
    job.face_tracks.append(
        FaceTrack(track_index=0, bbox={"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.3}, segments=[[0, 5]])
    )
    job.events.append(JobEvent(event_type="created", to_status=JobStatus.CREATED.value))
    session.add(job)
    session.commit()
    return job


def test_models_round_trip_with_defaults(engine: Engine) -> None:
    with Session(engine) as session:
        job = _seed(session)
        loaded = session.get(Job, job.id)
        assert loaded is not None
        assert loaded.status is JobStatus.CREATED
        assert loaded.params == {}
        assert loaded.cancel_requested is False
        assert loaded.face_tracks[0].quality_flags == []


def test_enums_are_stored_as_plain_values(engine: Engine) -> None:
    with Session(engine) as session:
        _seed(session)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT status FROM jobs")).scalar_one() == "created"
        assert conn.execute(text("SELECT kind FROM media_files")).scalar_one() == "video"


def test_deleting_a_job_cascades_to_tracks_and_events(engine: Engine) -> None:
    with Session(engine) as session:
        job = _seed(session)
        session.delete(job)
        session.commit()
        assert session.scalars(select(FaceTrack)).all() == []
        assert session.scalars(select(JobEvent)).all() == []
        assert session.scalars(select(MediaFile)).one()  # media is deleted by the service layer


def test_foreign_keys_are_enforced(engine: Engine) -> None:
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar_one() == 1


def test_migrations_match_models(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    command.upgrade(alembic_config(url), "head")
    engine = create_db_engine(url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"Models and migrations differ; create a new migration: {diff}"


def test_migrations_downgrade_cleanly(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    config = alembic_config(url)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    with create_db_engine(url).connect() as conn:
        tables = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).scalars()
        assert set(tables) <= {"alembic_version"}
