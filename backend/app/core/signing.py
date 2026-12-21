"""Short-lived signed tokens for file URLs.

A token is ``<base64url(json)>.<base64url(hmac-sha256)>``. The JSON holds a ``purpose``
(so a download token cannot be used as an upload token), a payload and an expiry time.
Tokens travel in the URL *query string* (``?token=...``), like S3 presigned URLs. The
access log never records query strings, so tokens do not reach the logs.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Literal

Purpose = Literal["worker-download", "worker-upload", "user-media"]


class InvalidSignatureError(ValueError):
    """The token is malformed, tampered with, expired or for another purpose."""


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _mac(secret: str, body: str) -> str:
    digest = hmac.new(secret.encode(), body.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(digest)


def sign(
    secret: str,
    purpose: Purpose,
    payload: dict[str, Any],
    ttl_seconds: int,
    *,
    now: float | None = None,
) -> str:
    """Create a token that expires ``ttl_seconds`` from ``now``."""
    issued = time.time() if now is None else now
    message = {"pur": purpose, "exp": int(issued + ttl_seconds), "p": payload}
    body = _b64encode(json.dumps(message, separators=(",", ":"), sort_keys=True).encode())
    return f"{body}.{_mac(secret, body)}"


def verify(
    secret: str, purpose: Purpose, token: str, *, now: float | None = None
) -> dict[str, Any]:
    """Return the payload of a valid token, or raise :class:`InvalidSignatureError`."""
    body, _, signature = token.partition(".")
    if not body or not signature:
        raise InvalidSignatureError("malformed token")
    if not hmac.compare_digest(signature, _mac(secret, body)):
        raise InvalidSignatureError("bad signature")
    try:
        message = json.loads(_b64decode(body))
    except (ValueError, UnicodeDecodeError):
        raise InvalidSignatureError("malformed token") from None
    if message.get("pur") != purpose:
        raise InvalidSignatureError("wrong purpose")
    if int(message.get("exp", 0)) < (time.time() if now is None else now):
        raise InvalidSignatureError("expired")
    payload = message.get("p")
    if not isinstance(payload, dict):
        raise InvalidSignatureError("malformed token")
    return payload
