"""Accept, validate and store uploaded video and audio files.

A file is checked three ways before it is accepted: its extension, its first bytes
(magic number), and ffprobe. Limits are enforced while the file is copied, so an
oversized file is never fully stored.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import PurePath
from typing import BinaryIO, Literal

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    ConflictError,
    InvalidMediaError,
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from app.db.base import utcnow
from app.db.models import MediaFile, MediaKind
from app.media.probe import MediaProbe, MediaProbeError, probe_file
from app.media.sniff import SNIFF_BYTES, sniff_container
from app.repositories import media as media_repo
from app.services.artifacts import delete_media
from app.storage.base import StorageBackend, StorageLimitExceededError, generate_key

UploadKind = Literal["video", "audio"]
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class _Rules:
    extensions: frozenset[str]
    containers: frozenset[str]
    codecs: frozenset[str]
    content_types: dict[str, str]


RULES: dict[UploadKind, _Rules] = {
    "video": _Rules(
        extensions=frozenset({"mp4", "mov", "m4v"}),
        containers=frozenset({"iso_bmff"}),
        codecs=frozenset({"h264", "hevc", "mpeg4"}),
        content_types={"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime"},
    ),
    "audio": _Rules(
        extensions=frozenset({"wav", "mp3", "flac", "m4a", "aac"}),
        containers=frozenset({"riff_wave", "mp3", "flac", "iso_bmff", "adts"}),
        codecs=frozenset(
            {"pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le", "mp3", "flac", "aac", "alac"}
        ),
        content_types={
            "wav": "audio/wav",
            "mp3": "audio/mpeg",
            "flac": "audio/flac",
            "m4a": "audio/mp4",
            "aac": "audio/aac",
        },
    ),
}

_SAFE_NAME = re.compile(r"[^\w .()\-]+", re.UNICODE)


def display_filename(name: str | None) -> str | None:
    """A safe display name: no directories, no control characters, at most 200 characters."""
    if not name:
        return None
    base = PurePath(name.replace("\\", "/")).name
    cleaned = _SAFE_NAME.sub("_", base).strip(" .")
    return cleaned[:200] or None


def _extension(name: str | None) -> str:
    if not name or "." not in name:
        return ""
    return name.rsplit(".", 1)[-1].lower()


def _chunks(head: bytes, stream: BinaryIO) -> Iterable[bytes]:
    if head:
        yield head
    while chunk := stream.read(_CHUNK):
        yield chunk


def validate_probe(kind: UploadKind, probe: MediaProbe, settings: Settings) -> None:
    """Raise :class:`InvalidMediaError` (with a specific code) if a limit is broken."""
    rules = RULES[kind]
    limit = settings.max_media_duration_seconds
    if probe.duration_seconds <= 0:
        raise InvalidMediaError("The file has no playable duration.", code="unreadable_media")
    if probe.duration_seconds > limit:
        raise InvalidMediaError(
            f"The file is {probe.duration_seconds:.0f} s long. The limit is {limit:.0f} s.",
            code="media_too_long",
        )
    if kind == "video":
        video = probe.video
        if video is None:
            raise InvalidMediaError("The file has no video track.", code="no_video_stream")
        if video.codec not in rules.codecs:
            raise InvalidMediaError(
                f"Video codec '{video.codec}' is not supported. Use H.264 or H.265.",
                code="unsupported_codec",
            )
        long_side = max(video.display_width, video.display_height)
        short_side = min(video.display_width, video.display_height)
        if long_side > settings.max_video_long_side or short_side > settings.max_video_short_side:
            raise InvalidMediaError(
                f"The video is {video.display_width}x{video.display_height}. The maximum is "
                f"{settings.max_video_long_side}x{settings.max_video_short_side}.",
                code="resolution_too_high",
            )
        if video.fps < settings.min_video_fps:
            raise InvalidMediaError(
                f"The video has {video.fps:.1f} frames per second. The minimum is "
                f"{settings.min_video_fps:.0f}.",
                code="frame_rate_too_low",
            )
    else:
        audio = probe.audio
        if audio is None:
            raise InvalidMediaError("The file has no audio track.", code="no_audio_stream")
        if audio.codec not in rules.codecs:
            raise InvalidMediaError(
                f"Audio codec '{audio.codec}' is not supported.", code="unsupported_codec"
            )
        if probe.duration_seconds < 1.0:
            raise InvalidMediaError(
                "The song must be at least 1 second long.", code="media_too_short"
            )


def store_upload(
    db: Session,
    storage: StorageBackend,
    settings: Settings,
    *,
    owner_id: uuid.UUID,
    kind: UploadKind,
    filename: str | None,
    stream: BinaryIO,
) -> MediaFile:
    """Validate and store one uploaded file. Nothing is kept if validation fails."""
    rules = RULES[kind]
    extension = _extension(filename)
    if extension not in rules.extensions:
        allowed = ", ".join(sorted(rules.extensions))
        raise UnsupportedMediaTypeError(
            f"Unsupported {kind} file type. Allowed: {allowed}.", code="unsupported_file_type"
        )
    head = stream.read(SNIFF_BYTES)
    if sniff_container(head) not in rules.containers:
        raise UnsupportedMediaTypeError(
            f"The file content is not a valid {kind} file (it does not match .{extension}).",
            code="unsupported_file_type",
        )

    max_bytes = settings.max_video_bytes if kind == "video" else settings.max_audio_bytes
    key = generate_key(f"uploads/{kind}", extension)
    try:
        stored = storage.save(key, _chunks(head, stream), max_bytes=max_bytes)
    except StorageLimitExceededError:
        raise PayloadTooLargeError(
            f"The file is larger than {max_bytes // (1024 * 1024)} MB.", code="file_too_large"
        ) from None

    try:
        probe = probe_file(storage.local_path(key), settings.ffprobe_binary)
        validate_probe(kind, probe, settings)
    except MediaProbeError:
        storage.delete(key)
        raise InvalidMediaError(
            "The file could not be read. It may be damaged.", code="unreadable_media"
        ) from None
    except InvalidMediaError:
        storage.delete(key)
        raise

    media = MediaFile(
        owner_id=owner_id,
        kind=MediaKind.VIDEO if kind == "video" else MediaKind.AUDIO,
        storage_key=key,
        original_filename=display_filename(filename),
        content_type=rules.content_types[extension],
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        probe=probe.to_dict(),
        expires_at=utcnow() + timedelta(hours=settings.upload_retention_hours),
    )
    db.add(media)
    db.commit()
    return media


def delete_upload(
    db: Session, storage: StorageBackend, owner_id: uuid.UUID, media_id: uuid.UUID
) -> None:
    """Delete an upload the user owns, unless an unfinished job still needs it."""
    media = media_repo.get_owned(db, owner_id, media_id)
    if media is None or media.job_id is not None:
        raise NotFoundError("Upload not found.")
    if media_repo.is_used_by_active_job(db, media):
        raise ConflictError("This file is used by a job that is still running.")
    delete_media(db, storage, media)
    db.commit()
