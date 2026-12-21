"""File storage behind an interface (local disk now, S3-compatible later)."""

from app.storage.base import (
    InvalidStorageKeyError,
    StorageBackend,
    StorageError,
    StorageKeyExistsError,
    StorageLimitExceededError,
    StorageObjectNotFoundError,
    StoredObject,
    generate_key,
    validate_key,
)
from app.storage.local import LocalStorage

__all__ = [
    "InvalidStorageKeyError",
    "LocalStorage",
    "StorageBackend",
    "StorageError",
    "StorageKeyExistsError",
    "StorageLimitExceededError",
    "StorageObjectNotFoundError",
    "StoredObject",
    "generate_key",
    "validate_key",
]
