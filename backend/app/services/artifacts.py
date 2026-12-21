"""Files that belong to a job: storing, replacing and deleting them."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import utcnow
from app.db.models import ArtifactRole, Job, MediaFile, MediaKind
from app.repositories import media as media_repo
from app.storage.base import StorageBackend, generate_key

_KIND_BY_ROLE = {
    ArtifactRole.FACE_THUMBNAIL: MediaKind.THUMBNAIL,
    ArtifactRole.OUTPUT_VIDEO: MediaKind.OUTPUT,
}

# Kept after a job finishes. Everything else is an intermediate file and is deleted.
KEEP_AFTER_COMPLETION = frozenset({ArtifactRole.FACE_THUMBNAIL, ArtifactRole.OUTPUT_VIDEO})


def delete_media(db: Session, storage: StorageBackend, media: MediaFile) -> None:
    """Delete the stored file and its row."""
    storage.delete(media.storage_key)
    db.delete(media)


def store_artifact(
    db: Session,
    storage: StorageBackend,
    settings: Settings,
    job: Job,
    role: ArtifactRole,
    source: Path,
    *,
    content_type: str,
    extension: str,
    replace: bool = True,
    max_bytes: int | None = None,
) -> MediaFile:
    """Copy ``source`` into storage as a job artifact (replacing an older one by default)."""
    if replace:
        for old in media_repo.job_artifacts(db, job.id, role.value):
            delete_media(db, storage, old)
    key = generate_key(f"jobs/{job.id.hex}/{role.value}", extension)
    stored = storage.save_file(key, source, max_bytes=max_bytes)
    media = MediaFile(
        owner_id=job.owner_id,
        kind=_KIND_BY_ROLE.get(role, MediaKind.INTERMEDIATE),
        storage_key=key,
        content_type=content_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        job_id=job.id,
        role=role.value,
        # Safety net: retention never deletes files of an active job, so this only
        # matters once the job has finished or been abandoned.
        expires_at=utcnow() + timedelta(hours=settings.upload_retention_hours),
    )
    db.add(media)
    db.flush()
    return media


def delete_intermediates(db: Session, storage: StorageBackend, job: Job) -> None:
    """Delete working files that are not needed once the job has finished."""
    for media in media_repo.job_artifacts(db, job.id):
        if media.role not in KEEP_AFTER_COMPLETION:
            delete_media(db, storage, media)


def delete_all_artifacts(db: Session, storage: StorageBackend, job: Job) -> None:
    for media in media_repo.job_artifacts(db, job.id):
        delete_media(db, storage, media)
