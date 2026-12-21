"""Local-disk storage for development and single-machine deployments."""

from __future__ import annotations

import contextlib
import hashlib
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import BinaryIO

from app.storage.base import (
    InvalidStorageKeyError,
    StorageKeyExistsError,
    StorageLimitExceededError,
    StorageObjectNotFoundError,
    StoredObject,
    validate_key,
)


class LocalStorage:
    """Stores objects as files under ``root``. Writes are atomic: temp file, then rename."""

    def __init__(self, root: Path) -> None:
        self._root = root.expanduser().resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        validate_key(key)
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):
            # e.g. a symlink inside the root that points elsewhere
            raise InvalidStorageKeyError("storage key resolves outside the storage root")
        return path

    def local_path(self, key: str) -> Path:
        """Filesystem path of an existing object (for ffmpeg/OpenCV and file responses)."""
        path = self._path(key)
        if not path.is_file():
            raise StorageObjectNotFoundError("object not found")
        return path

    def save_file(self, key: str, source: Path, *, max_bytes: int | None = None) -> StoredObject:
        """Copy a local file into storage (streamed, hashed)."""
        with source.open("rb") as handle:
            return self.save(key, iter(lambda: handle.read(1024 * 1024), b""), max_bytes=max_bytes)

    def save(
        self, key: str, chunks: Iterable[bytes], *, max_bytes: int | None = None
    ) -> StoredObject:
        """Stream ``chunks`` to a new file, enforcing ``max_bytes``."""
        path = self._path(key)
        if path.exists():
            raise StorageKeyExistsError("an object already exists under this key")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.part")

        digest = hashlib.sha256()
        size = 0
        try:
            with tmp.open("xb") as handle:
                for chunk in chunks:
                    size += len(chunk)
                    if max_bytes is not None and size > max_bytes:
                        raise StorageLimitExceededError(f"object exceeds {max_bytes} bytes")
                    digest.update(chunk)
                    handle.write(chunk)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        return StoredObject(key=key, size_bytes=size, sha256=digest.hexdigest())

    def open(self, key: str) -> BinaryIO:
        """Open the object for binary reading."""
        try:
            return self._path(key).open("rb")
        except FileNotFoundError:
            raise StorageObjectNotFoundError("object not found") from None

    def exists(self, key: str) -> bool:
        """True if the object exists."""
        return self._path(key).is_file()

    def size(self, key: str) -> int:
        """Object size in bytes."""
        try:
            return self._path(key).stat().st_size
        except FileNotFoundError:
            raise StorageObjectNotFoundError("object not found") from None

    def delete(self, key: str) -> bool:
        """Delete the object. Returns False if it was already gone."""
        path = self._path(key)
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        return True

    def healthcheck(self) -> bool:
        """Write and remove a small probe file."""
        probe = self._root / f".healthcheck-{uuid.uuid4().hex}"
        try:
            probe.write_bytes(b"ok")
        except OSError:
            return False
        finally:
            with contextlib.suppress(OSError):
                probe.unlink(missing_ok=True)
        return True
