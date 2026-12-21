"""HTTP client for the backend's worker API (contract v1)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import httpx

from lipsync_contracts.worker_v1 import (
    CompleteRequest,
    FailRequest,
    Heartbeat,
    HeartbeatResponse,
    InputFile,
    JobSpec,
    LeaseRequest,
    OutputTarget,
    UploadedOutput,
)

_CHUNK = 1024 * 1024
_USER_AGENT = "tunelips-gpu-worker/0.1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _error_code(response: httpx.Response) -> str:
    try:
        return str(response.json().get("code", "lease_lost"))
    except ValueError:
        return "lease_lost"


class LeaseLostError(Exception):
    """The backend says this worker no longer owns the job (cancelled, deleted, expired)."""


class TransferError(Exception):
    """A file download or upload failed or did not verify."""


class BackendClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
        http: httpx.Client | None = None,
        files_http: httpx.Client | None = None,
    ) -> None:
        self._http = http or httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}", "User-Agent": _USER_AGENT},
            timeout=timeout,
        )
        # File transfers use signed URLs, which carry their own permission. They go through
        # a separate client that never sends the worker token (presigned S3 URLs, for
        # example, reject extra Authorization headers).
        self._files = files_http or httpx.Client(
            headers={"User-Agent": _USER_AGENT}, timeout=httpx.Timeout(300.0, connect=30.0)
        )

    def close(self) -> None:
        self._http.close()
        self._files.close()

    def _post(self, path: str, body: Any) -> httpx.Response:
        response = self._http.post(path, json=body.model_dump(mode="json"))
        if response.status_code in (404, 409):
            raise LeaseLostError(_error_code(response))
        response.raise_for_status()
        return response

    def lease(self, request: LeaseRequest) -> JobSpec | None:
        response = self._http.post("/api/v1/worker/lease", json=request.model_dump(mode="json"))
        if response.status_code == 204:
            return None
        response.raise_for_status()
        return JobSpec.model_validate_json(response.content)

    def heartbeat(self, job_id: str, beat: Heartbeat) -> HeartbeatResponse:
        response = self._post(f"/api/v1/worker/jobs/{job_id}/heartbeat", beat)
        return HeartbeatResponse.model_validate_json(response.content)

    def complete(self, job_id: str, request: CompleteRequest) -> None:
        self._post(f"/api/v1/worker/jobs/{job_id}/complete", request)

    def fail(self, job_id: str, request: FailRequest) -> None:
        self._post(f"/api/v1/worker/jobs/{job_id}/fail", request)

    def download(self, item: InputFile, target: Path) -> None:
        """Download an input and verify its size and SHA-256."""
        digest = hashlib.sha256()
        size = 0
        # Signed URLs carry their own authorisation, so no bearer header is sent.
        with self._files.stream("GET", str(item.url)) as response:
            if response.status_code != 200:
                raise TransferError(f"download failed with HTTP {response.status_code}")
            with target.open("wb") as handle:
                for chunk in response.iter_bytes(_CHUNK):
                    size += len(chunk)
                    if size > item.size_bytes:
                        raise TransferError("download larger than announced")
                    digest.update(chunk)
                    handle.write(chunk)
        if size != item.size_bytes or digest.hexdigest() != item.sha256:
            raise TransferError("downloaded file failed verification")

    def upload(self, target: OutputTarget, source: Path) -> UploadedOutput:
        size = source.stat().st_size
        if size > target.max_bytes:
            raise TransferError("output larger than allowed")

        def chunks() -> Any:
            with source.open("rb") as handle:
                while chunk := handle.read(_CHUNK):
                    yield chunk

        response = self._files.put(
            str(target.upload_url),
            content=chunks(),
            headers={"Content-Type": target.content_type, "Content-Length": str(size)},
        )
        if response.status_code in (404, 409):
            raise LeaseLostError("upload rejected")
        if response.status_code != 200:
            raise TransferError(f"upload failed with HTTP {response.status_code}")
        uploaded = UploadedOutput.model_validate_json(response.content)
        if uploaded.sha256 != _sha256(source) or uploaded.size_bytes != size:
            raise TransferError("uploaded file failed verification")
        return uploaded
