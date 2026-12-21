from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from lipsync_contracts.schema_export import SCHEMA_PATH, render_schema
from lipsync_contracts.worker_v1 import (
    CompleteRequest,
    FailRequest,
    Heartbeat,
    JobSpec,
    LeaseRequest,
    WorkerErrorCode,
)

SHA = "a" * 64


def job_spec_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "job_id": str(uuid4()),
        "attempt": 1,
        "lease_expires_at": datetime(2027, 1, 1, tzinfo=timezone.utc).isoformat(),
        "heartbeat_interval_seconds": 10,
        "model": {"name": "musetalk", "version": "1.5"},
        "params": {"preset": "quality"},
        "seed": 42,
        "inputs": [
            {
                "role": "face_crop_video",
                "url": "https://backend.example/files/abc?sig=x",
                "sha256": SHA,
                "size_bytes": 1024,
                "content_type": "video/mp4",
            },
            {
                "role": "conditioning_audio",
                "url": "https://backend.example/files/def?sig=y",
                "sha256": SHA,
                "size_bytes": 2048,
                "content_type": "audio/wav",
            },
        ],
        "outputs": [
            {
                "role": "generated_crop_video",
                "upload_url": "https://backend.example/upload/ghi?sig=z",
                "max_bytes": 10_000_000,
                "content_type": "video/mp4",
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_job_spec_round_trips_through_json() -> None:
    spec = JobSpec.model_validate(job_spec_payload())
    again = JobSpec.model_validate_json(spec.model_dump_json())
    assert again == spec
    assert spec.contract_version == "1"


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        JobSpec.model_validate(job_spec_payload(internal_path="/srv/storage/x.mp4"))


def test_duplicate_input_roles_are_rejected() -> None:
    payload = job_spec_payload()
    payload["inputs"].append(payload["inputs"][0])
    with pytest.raises(ValidationError, match="duplicate roles in inputs"):
        JobSpec.model_validate(payload)


@pytest.mark.parametrize("bad_sha", ["A" * 64, "a" * 63, "z" * 64])
def test_invalid_sha256_is_rejected(bad_sha: str) -> None:
    payload = job_spec_payload()
    payload["inputs"][0]["sha256"] = bad_sha
    with pytest.raises(ValidationError):
        JobSpec.model_validate(payload)


def test_wrong_contract_version_is_rejected() -> None:
    with pytest.raises(ValidationError):
        JobSpec.model_validate(job_spec_payload(contract_version="2"))


@pytest.mark.parametrize("progress", [-0.1, 1.01])
def test_heartbeat_progress_bounds(progress: float) -> None:
    with pytest.raises(ValidationError):
        Heartbeat(progress=progress, stage="generating")


def test_messages_are_immutable() -> None:
    beat = Heartbeat(progress=0.5, stage="generating")
    with pytest.raises(ValidationError):
        beat.progress = 0.9  # type: ignore[misc]


def test_lease_request_requires_at_least_one_adapter() -> None:
    with pytest.raises(ValidationError):
        LeaseRequest.model_validate({"capabilities": {"worker_version": "0.1", "adapters": []}})


def test_complete_and_fail_requests() -> None:
    complete = CompleteRequest.model_validate(
        {
            "outputs": [{"role": "generated_crop_video", "sha256": SHA, "size_bytes": 10}],
            "metrics": {
                "adapter": {"name": "musetalk", "version": "1.5"},
                "elapsed_seconds": 12.5,
                "frames": 250,
                "gpu_name": "Tesla T4",
                "peak_vram_mb": 3900.0,
            },
        }
    )
    assert complete.metrics.frames == 250
    fail = FailRequest(error_code=WorkerErrorCode.GPU_OUT_OF_MEMORY, message="OOM", retryable=True)
    assert fail.model_dump(mode="json")["error_code"] == "gpu_out_of_memory"


def test_committed_json_schema_is_up_to_date() -> None:
    assert SCHEMA_PATH.exists(), "Run `make schema` to generate the contract schema."
    committed = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert committed == json.loads(render_schema()), "Schema is stale: run `make schema`."
