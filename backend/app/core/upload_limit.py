"""Reject oversized uploads before the body is read.

The multipart parser spools files to disk, so the size must be checked from the
``Content-Length`` header first, and counted while the body streams in (in case the
header is wrong).
"""

from __future__ import annotations

import json

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import PROBLEM_CONTENT_TYPE

MULTIPART_OVERHEAD = 64 * 1024


class UploadTooLargeError(Exception):
    """The body grew past the limit while streaming."""


class UploadLimitMiddleware:
    def __init__(self, app: ASGIApp, *, path: str, max_body_bytes: int) -> None:
        self.app = app
        self.path = path
        self.max_body_bytes = max_body_bytes + MULTIPART_OVERHEAD

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != self.path:
            await self.app(scope, receive, send)
            return
        length = Headers(scope=scope).get("content-length")
        if length is None or not length.isdigit():
            await self._reject(scope, send, 411, "length_required", "Content-Length is required.")
            return
        if int(length) > self.max_body_bytes:
            limit_mb = self.max_body_bytes // (1024 * 1024)
            await self._reject(
                scope, send, 413, "file_too_large", f"The upload is larger than {limit_mb} MB."
            )
            return

        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    raise UploadTooLargeError
            return message

        await self.app(scope, counting_receive, send)

    @staticmethod
    async def _reject(scope: Scope, send: Send, status: int, code: str, detail: str) -> None:
        body = {
            "type": f"/problems/{code}",
            "title": "Upload rejected",
            "status": status,
            "code": code,
            "detail": detail,
            "request_id": scope.get("state", {}).get("request_id"),
        }
        payload = json.dumps(body).encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", PROBLEM_CONTENT_TYPE.encode()),
                    (b"content-length", str(len(payload)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": payload})
