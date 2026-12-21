"""Build and check short-lived signed URLs for files.

Browsers cannot attach an ``Authorization`` header to ``<video src>``, and GPU workers
should not hold user credentials. Both get URLs signed for one file, one purpose and a
limited time instead.
"""

from __future__ import annotations

import math
import time
import uuid
from typing import Any

from app.core.config import Settings
from app.core.errors import ForbiddenError
from app.core.signing import InvalidSignatureError, Purpose, sign, verify

USER_MEDIA_PATH = "/api/v1/media"
WORKER_FILES_PATH = "/api/v1/worker/files"
WORKER_UPLOADS_PATH = "/api/v1/worker/uploads"
URL_STABILITY_WINDOW_SECONDS = 300


def _url(settings: Settings, path: str, token: str, base_url: str | None = None) -> str:
    base = (base_url or settings.public_base_url).rstrip("/")
    return f"{base}{path}?token={token}"


def _sign(settings: Settings, purpose: Purpose, payload: dict[str, Any], ttl: int | None) -> str:
    """Sign with an issue time rounded down to a time window, so the same file gets the same
    URL for a while. The browser can then cache it instead of re-downloading on every poll.
    Validity is between ``ttl - window`` and ``ttl``."""
    lifetime = ttl or settings.signed_url_ttl_seconds
    window = max(1, min(URL_STABILITY_WINDOW_SECONDS, lifetime // 4))
    issued = math.floor(time.time() / window) * window
    return sign(settings.signing_secret.get_secret_value(), purpose, payload, lifetime, now=issued)


def user_media_url(settings: Settings, media_id: uuid.UUID, *, download: bool = False) -> str:
    token = _sign(settings, "user-media", {"m": media_id.hex, "d": int(download)}, None)
    return _url(settings, f"{USER_MEDIA_PATH}/{media_id}", token)


def worker_download_url(
    settings: Settings, media_id: uuid.UUID, job_id: uuid.UUID, base_url: str | None = None
) -> str:
    token = _sign(settings, "worker-download", {"m": media_id.hex, "j": job_id.hex}, None)
    return _url(settings, f"{WORKER_FILES_PATH}/{media_id}", token, base_url)


def worker_upload_url(
    settings: Settings,
    job_id: uuid.UUID,
    worker_id: uuid.UUID,
    role: str,
    attempt: int,
    base_url: str | None = None,
) -> str:
    payload = {"j": job_id.hex, "w": worker_id.hex, "r": role, "a": attempt}
    token = _sign(settings, "worker-upload", payload, None)
    return _url(settings, f"{WORKER_UPLOADS_PATH}/{job_id}", token, base_url)


def check(settings: Settings, purpose: Purpose, token: str | None) -> dict[str, Any]:
    """Return the payload of a valid token. Every failure looks the same to the caller."""
    if not token:
        raise ForbiddenError("Missing or invalid file link.", code="invalid_file_link")
    try:
        return verify(settings.signing_secret.get_secret_value(), purpose, token)
    except InvalidSignatureError:
        raise ForbiddenError(
            "This file link is invalid or has expired.", code="invalid_file_link"
        ) from None
