from __future__ import annotations

import hashlib
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from lipsync_ai.adapters.base import AdapterCapabilities
from lipsync_ai.adapters.mock import MockAdapter
from lipsync_ai.common.device import CPU_DEVICE
from lipsync_ai.worker.client import TransferError
from lipsync_ai.worker.runner import Worker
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
    WorkerErrorCode,
)

SHA = "a" * 64


class QuickMock(MockAdapter):
    def capabilities(self) -> AdapterCapabilities:
        return replace(super().capabilities(), default_params={"steps": 3, "step_delay": 0})


class CrashingMock(QuickMock):
    def generate(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("model exploded")


def spec() -> JobSpec:
    def inp(role: str) -> dict[str, Any]:
        return {
            "role": role,
            "url": f"http://b/{role}",
            "sha256": SHA,
            "size_bytes": 4,
            "content_type": "x/y",
        }

    return JobSpec.model_validate(
        {
            "job_id": str(uuid.uuid4()),
            "attempt": 1,
            "lease_expires_at": datetime(2030, 1, 1, tzinfo=timezone.utc).isoformat(),
            "heartbeat_interval_seconds": 1,
            "model": {"name": "mock", "version": "0"},
            "seed": 0,
            "inputs": [inp("face_crop_video"), inp("crop_boxes"), inp("conditioning_audio")],
            "outputs": [
                {
                    "role": "generated_crop_video",
                    "upload_url": "http://b/up",
                    "max_bytes": 100,
                    "content_type": "video/mp4",
                }
            ],
        }
    )


class FakeClient:
    def __init__(self, *, cancel: bool = False, broken_download: bool = False) -> None:
        self.cancel = cancel
        self.broken_download = broken_download
        self.completed: list[CompleteRequest] = []
        self.failed: list[FailRequest] = []
        self.leases: list[JobSpec | None] = []

    def lease(self, request: LeaseRequest) -> JobSpec | None:
        assert request.capabilities.adapters[0].name == "mock"
        return self.leases.pop(0) if self.leases else None

    def heartbeat(self, job_id: str, beat: Heartbeat) -> HeartbeatResponse:
        return HeartbeatResponse(cancel=self.cancel, lease_expires_at=datetime.now(timezone.utc))

    def download(self, item: InputFile, target: Path) -> None:
        if self.broken_download:
            raise TransferError("checksum mismatch")
        target.write_bytes(b"data")

    def upload(self, target: OutputTarget, source: Path) -> UploadedOutput:
        data = source.read_bytes()
        return UploadedOutput(
            role=target.role, sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data)
        )

    def complete(self, job_id: str, request: CompleteRequest) -> None:
        self.completed.append(request)

    def fail(self, job_id: str, request: FailRequest) -> None:
        self.failed.append(request)


def make_worker(client: FakeClient, adapter: MockAdapter, tmp_path: Path) -> Worker:
    return Worker(client, [adapter], CPU_DEVICE, scratch_root=tmp_path)  # type: ignore[arg-type]


def test_successful_job_completes_and_cleans_scratch(tmp_path: Path) -> None:
    client = FakeClient()
    client.leases = [spec()]
    worker = make_worker(client, QuickMock(), tmp_path)
    assert worker.run_once() is True
    assert len(client.completed) == 1 and not client.failed
    assert client.completed[0].metrics.adapter.name == "mock"
    assert list(tmp_path.iterdir()) == []  # no user media left on the worker
    assert worker.run_once() is False  # nothing more to lease


@pytest.mark.parametrize(
    ("client_kwargs", "adapter", "code", "retryable"),
    [
        ({"cancel": True}, QuickMock(), WorkerErrorCode.CANCELLED, False),
        ({"broken_download": True}, QuickMock(), WorkerErrorCode.INPUT_DOWNLOAD_FAILED, True),
        ({}, CrashingMock(), WorkerErrorCode.MODEL_ERROR, True),
    ],
)
def test_failures_are_reported(
    tmp_path: Path,
    client_kwargs: dict[str, bool],
    adapter: MockAdapter,
    code: WorkerErrorCode,
    retryable: bool,
) -> None:
    client = FakeClient(**client_kwargs)
    if client_kwargs.get("cancel"):
        # Make generation slow enough for the heartbeat to deliver the cancel flag.
        adapter = type("SlowMock", (MockAdapter,), {})()
    worker = make_worker(client, adapter, tmp_path)
    job = spec()
    if client_kwargs.get("cancel"):
        job = job.model_copy(update={"params": {"steps": 50, "step_delay": 0.05}})
    worker.process(job)
    assert not client.completed
    assert [f.error_code for f in client.failed] == [code]
    assert client.failed[0].retryable is retryable
    assert "model exploded" not in client.failed[0].message  # no internal details
    assert list(tmp_path.iterdir()) == []


def test_worker_refuses_to_start_without_adapters() -> None:
    with pytest.raises(ValueError, match="no adapter"):
        Worker(FakeClient(), [], CPU_DEVICE)  # type: ignore[arg-type]
