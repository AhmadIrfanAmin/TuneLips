"""Admin commands.

python -m app.cli create-worker --name colab-t4     # prints a worker token once
python -m app.cli download-models                   # face detection model (232 KB)
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.db.session import create_db_engine, create_session_factory
from app.services import worker_jobs

YUNET_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
    "face_detection_yunet/face_detection_yunet_2023mar.onnx"
)
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
YUNET_MAX_BYTES = 2 * 1024 * 1024


def _out(text: str) -> None:
    sys.stdout.write(text + "\n")


def download_models(target: Path) -> None:
    """Download the YuNet model (MIT licence) and verify its checksum."""
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == YUNET_SHA256:
        _out(f"Face model already present: {target.name}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    # httpx bundles CA certificates (python.org builds on macOS do not ship any).
    response = httpx.get(YUNET_URL, timeout=60, follow_redirects=True)
    response.raise_for_status()
    data = response.content
    if len(data) > YUNET_MAX_BYTES or hashlib.sha256(data).hexdigest() != YUNET_SHA256:
        raise SystemExit("Downloaded face model failed its checksum. Not saved.")
    tmp = target.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(target)
    _out(f"Face model saved: {target.name} ({len(data)} bytes, SHA-256 verified)")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-worker", help="Register a GPU worker and print its token")
    create.add_argument("--name", required=True)
    create.add_argument("--quiet", action="store_true", help="Print only the token")
    sub.add_parser("download-models", help="Download the face detection model")
    args = parser.parse_args(argv)

    settings = get_settings()
    if args.command == "download-models":
        download_models(settings.face_model_path)
        return

    engine = create_db_engine(settings.database_url)
    with create_session_factory(engine)() as db:
        worker, token = worker_jobs.create_worker(db, args.name)
    engine.dispose()
    if args.quiet:
        _out(token)
    else:
        _out(f"Worker '{worker.name}' created. Its token is shown only once:\n{token}")


if __name__ == "__main__":
    main()
