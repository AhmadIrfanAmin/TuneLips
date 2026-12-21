from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from app.storage import (
    InvalidStorageKeyError,
    LocalStorage,
    StorageKeyExistsError,
    StorageLimitExceededError,
    StorageObjectNotFoundError,
    generate_key,
    validate_key,
)


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path / "root")


def test_generate_key_format() -> None:
    key = generate_key("uploads/video", ".MP4")
    assert re.fullmatch(r"uploads/video/[0-9a-f]{32}\.mp4", key)
    assert generate_key("x") != generate_key("x")


@pytest.mark.parametrize(
    "key",
    ["", "../etc/passwd", "/abs/path", "a/../b", "a//b", "A/b", "a\\b", ".hidden", "a/b.", "a b"],
)
def test_invalid_keys_rejected(key: str) -> None:
    with pytest.raises(InvalidStorageKeyError):
        validate_key(key)


@pytest.mark.parametrize(("prefix", "ext"), [("../x", None), ("x", "mp4/../../"), ("x", "a.b")])
def test_generate_key_rejects_bad_parts(prefix: str, ext: str | None) -> None:
    with pytest.raises(InvalidStorageKeyError):
        generate_key(prefix, ext)


def test_save_and_read_back(storage: LocalStorage) -> None:
    key = generate_key("uploads/audio", "wav")
    stored = storage.save(key, [b"hello ", b"world"])
    assert stored.size_bytes == 11
    assert stored.sha256 == hashlib.sha256(b"hello world").hexdigest()
    assert storage.exists(key)
    assert storage.size(key) == 11
    with storage.open(key) as handle:
        assert handle.read() == b"hello world"


def test_size_limit_leaves_nothing_behind(storage: LocalStorage, tmp_path: Path) -> None:
    key = generate_key("uploads/video", "mp4")
    with pytest.raises(StorageLimitExceededError):
        storage.save(key, [b"x" * 6, b"x" * 6], max_bytes=10)
    assert not storage.exists(key)
    assert not any(p.is_file() for p in (tmp_path / "root").rglob("*"))


def test_objects_are_never_overwritten(storage: LocalStorage) -> None:
    key = generate_key("uploads/video", "mp4")
    storage.save(key, [b"first"])
    with pytest.raises(StorageKeyExistsError):
        storage.save(key, [b"second"])


def test_delete_is_idempotent(storage: LocalStorage) -> None:
    key = generate_key("outputs", "mp4")
    storage.save(key, [b"data"])
    assert storage.delete(key) is True
    assert storage.delete(key) is False


def test_missing_object(storage: LocalStorage) -> None:
    key = generate_key("outputs", "mp4")
    with pytest.raises(StorageObjectNotFoundError):
        storage.open(key)
    with pytest.raises(StorageObjectNotFoundError):
        storage.size(key)


def test_symlink_escape_is_blocked(storage: LocalStorage, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret").write_bytes(b"secret")
    (tmp_path / "root" / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(InvalidStorageKeyError):
        storage.open("link/secret")


def test_healthcheck(storage: LocalStorage) -> None:
    assert storage.healthcheck() is True
