"""The worker loop: lease -> download -> generate (with heartbeats) -> upload -> complete."""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from lipsync_ai import __version__
from lipsync_ai.adapters.base import (
    GenerationCancelledError,
    GenerationRequest,
    InvalidGenerationInputError,
    LipSyncAdapter,
)
from lipsync_ai.common.device import DeviceInfo
from lipsync_ai.worker.client import BackendClient, LeaseLostError, TransferError
from lipsync_contracts.worker_v1 import (
    AdapterCapability,
    CompleteRequest,
    FailRequest,
    GenerationMetrics,
    Heartbeat,
    InputRole,
    JobSpec,
    LeaseRequest,
    WorkerCapabilities,
    WorkerErrorCode,
)

logger = logging.getLogger("lipsync_ai.worker")


@dataclass
class _JobState:
    """Shared between the generation thread and the heartbeat thread."""

    progress: float = 0.0
    stage: str = "starting"
    cancel: bool = False
    lost: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)


class Worker:
    def __init__(
        self,
        client: BackendClient,
        adapters: list[LipSyncAdapter],
        device: DeviceInfo,
        *,
        weights_dir: Path | None = None,
        scratch_root: Path | None = None,
        poll_seconds: float = 3.0,
    ) -> None:
        if not adapters:
            raise ValueError("no adapter can run on this device")
        self.client = client
        self.adapters = {(a.capabilities().name, a.capabilities().version): a for a in adapters}
        self.device = device
        self.weights_dir = weights_dir
        self.scratch_root = scratch_root
        self.poll_seconds = poll_seconds
        self.stop_event = threading.Event()

    def capabilities(self) -> WorkerCapabilities:
        return WorkerCapabilities(
            worker_version=__version__,
            gpu_name=self.device.name if self.device.kind == "cuda" else None,
            gpu_vram_gb=self.device.vram_gb,
            adapters=[
                AdapterCapability(
                    name=c.name,
                    version=c.version,
                    min_vram_gb=c.min_vram_gb,
                    face_resolution=c.face_resolution,
                )
                for c in (a.capabilities() for a in self.adapters.values())
            ],
        )

    def run_forever(self) -> None:
        logger.info("worker started: %s", ", ".join(f"{n} {v}" for n, v in self.adapters))
        while not self.stop_event.is_set():
            try:
                worked = self.run_once()
            except httpx.TransportError:
                logger.warning("backend not reachable, retrying in %.0f s", self.poll_seconds)
                worked = False
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 401:
                    logger.error("the backend rejected this worker's token (HTTP 401)")
                else:
                    logger.warning("lease failed with HTTP %d", exc.response.status_code)
                worked = False
            except Exception:  # anything else: log and keep polling
                logger.exception("lease attempt failed")
                worked = False
            if not worked:
                self.stop_event.wait(self.poll_seconds)

    def run_once(self) -> bool:
        spec = self.client.lease(LeaseRequest(capabilities=self.capabilities()))
        if spec is None:
            return False
        self.process(spec)
        return True

    def process(self, spec: JobSpec) -> None:
        job_id = str(spec.job_id)
        logger.info("job %s leased (attempt %d)", job_id, spec.attempt)
        adapter = self.adapters[(spec.model.name, spec.model.version)]
        state = _JobState()
        scratch = Path(tempfile.mkdtemp(prefix="lipsync-job-", dir=self.scratch_root))
        beat_thread = threading.Thread(
            target=self._heartbeats,
            args=(job_id, spec.heartbeat_interval_seconds, state),
            daemon=True,
        )
        beat_thread.start()
        try:
            inputs = {}
            for item in spec.inputs:
                path = scratch / f"{item.role.value}"
                self.client.download(item, path)
                inputs[item.role] = path
            self._set(state, 0.05, "loading_model")
            if not adapter.is_loaded:
                adapter.load(self.device, self.weights_dir)
            started = time.perf_counter()
            result = adapter.generate(
                GenerationRequest(
                    face_video=inputs[InputRole.FACE_CROP_VIDEO],
                    audio=inputs[InputRole.CONDITIONING_AUDIO],
                    crop_boxes=inputs.get(InputRole.CROP_BOXES),
                    output_dir=scratch / "out",
                    params=spec.params,
                    seed=spec.seed,
                ),
                progress=lambda p, s: self._set(state, 0.05 + 0.85 * p, s),
                should_cancel=lambda: state.cancel or state.lost,
            )
            if state.lost:
                raise LeaseLostError("lease lost during generation")
            self._set(state, 0.92, "uploading")
            uploaded = self.client.upload(spec.outputs[0], result.output_video)
            caps = adapter.capabilities()
            self.client.complete(
                job_id,
                CompleteRequest(
                    outputs=[uploaded],
                    metrics=GenerationMetrics(
                        adapter=spec.model,
                        elapsed_seconds=round(time.perf_counter() - started, 3),
                        frames=result.frames,
                        gpu_name=self.device.name if self.device.kind == "cuda" else None,
                        peak_vram_mb=result.peak_vram_mb,
                        warnings=list(result.warnings)[:50],
                    ),
                ),
            )
            logger.info("job %s completed with %s %s", job_id, caps.name, caps.version)
        except LeaseLostError:
            logger.info("job %s: lease lost (cancelled, deleted or expired)", job_id)
        except GenerationCancelledError:
            self._report(job_id, WorkerErrorCode.CANCELLED, "cancelled", retryable=False)
        except InvalidGenerationInputError as exc:
            self._report(job_id, WorkerErrorCode.INPUT_INVALID, str(exc)[:500], retryable=False)
        except TransferError as exc:
            code = WorkerErrorCode.INPUT_DOWNLOAD_FAILED
            if state.stage == "uploading":
                code = WorkerErrorCode.OUTPUT_UPLOAD_FAILED
            self._report(job_id, code, str(exc)[:500], retryable=True)
        except Exception as exc:
            logger.exception("job %s failed", job_id)
            oom = type(exc).__name__ in {"OutOfMemoryError", "MemoryError"}
            code = WorkerErrorCode.GPU_OUT_OF_MEMORY if oom else WorkerErrorCode.MODEL_ERROR
            self._report(job_id, code, type(exc).__name__, retryable=True)
        finally:
            state.lost = True  # stops the heartbeat thread
            beat_thread.join(timeout=5)
            shutil.rmtree(scratch, ignore_errors=True)  # never keep user media on the worker

    @staticmethod
    def _set(state: _JobState, progress: float, stage: str) -> None:
        with state.lock:
            state.progress = max(state.progress, min(progress, 1.0))
            state.stage = stage

    def _heartbeats(self, job_id: str, interval: int, state: _JobState) -> None:
        """Send a heartbeat at least every ``interval`` seconds, and also when progress
        changes (at most once a second), so the UI's progress bar moves smoothly."""
        last_sent = 0.0
        last_value: tuple[float, str] | None = None
        while not state.lost:
            with state.lock:
                value = (round(state.progress, 3), state.stage[:50])
            now = time.monotonic()
            changed = value != last_value and now - last_sent >= 1.0
            if changed or now - last_sent >= interval:
                try:
                    reply = self.client.heartbeat(
                        job_id, Heartbeat(progress=value[0], stage=value[1])
                    )
                    state.cancel = state.cancel or reply.cancel
                    last_sent, last_value = now, value
                except LeaseLostError:
                    state.lost = True
                    return
                except Exception:
                    logger.warning("heartbeat failed for job %s", job_id)
                    last_sent = now
            time.sleep(0.2)

    def _report(self, job_id: str, code: WorkerErrorCode, message: str, *, retryable: bool) -> None:
        try:
            self.client.fail(
                job_id,
                FailRequest(error_code=code, message=message or code.value, retryable=retryable),
            )
        except LeaseLostError:
            pass
        except Exception:
            logger.exception("could not report failure for job %s", job_id)
