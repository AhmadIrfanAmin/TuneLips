"""Run the GPU worker.

    LIPSYNC_BACKEND_URL=http://localhost:8000 \\
    LIPSYNC_WORKER_TOKEN=lsw_... \\
    LIPSYNC_WORKER_ADAPTERS=mock \\
    python -m lipsync_ai.worker

Environment variables:
    LIPSYNC_BACKEND_URL      backend base URL (a tunnel URL when running on Colab)
    LIPSYNC_WORKER_TOKEN     token from `python -m app.cli create-worker`
    LIPSYNC_WORKER_ADAPTERS  comma-separated adapter names (default: mock)
    LIPSYNC_WEIGHTS_DIR      where model weights are cached (optional)
    LIPSYNC_WORKER_DEVICE    auto | cpu | cuda (default: auto)
"""

from __future__ import annotations

import logging
import os
import signal
import sys
from pathlib import Path
from types import FrameType
from typing import cast

from lipsync_ai.adapters.registry import default_registry
from lipsync_ai.common.device import DevicePreference, detect_device
from lipsync_ai.worker.client import BackendClient
from lipsync_ai.worker.runner import Worker


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs full (signed) URLs
    url = os.environ.get("LIPSYNC_BACKEND_URL", "http://localhost:8000")
    token = os.environ.get("LIPSYNC_WORKER_TOKEN", "")
    if not token:
        sys.exit(
            "LIPSYNC_WORKER_TOKEN is not set. Create one with: python -m app.cli create-worker"
        )
    names = [
        n.strip() for n in os.environ.get("LIPSYNC_WORKER_ADAPTERS", "mock").split(",") if n.strip()
    ]
    device = detect_device(cast(DevicePreference, os.environ.get("LIPSYNC_WORKER_DEVICE", "auto")))
    adapters = default_registry().supported_on(device, names)
    if not adapters:
        sys.exit(f"None of the adapters {names} can run on this device ({device.name}).")
    weights = os.environ.get("LIPSYNC_WEIGHTS_DIR")
    worker = Worker(
        BackendClient(url, token),
        adapters,
        device,
        weights_dir=Path(weights) if weights else None,
    )

    def _stop(_signum: int, _frame: FrameType | None) -> None:
        worker.stop_event.set()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    logging.getLogger("lipsync_ai.worker").info("device: %s (%s)", device.name, device.kind)
    worker.run_forever()
    worker.client.close()


if __name__ == "__main__":
    main()
