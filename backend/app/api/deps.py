"""FastAPI dependencies. All app-wide objects live on ``app.state``, never in module globals."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.storage.base import StorageBackend


def get_settings_dep(request: Request) -> Settings:
    """Settings of the running app."""
    return cast(Settings, request.app.state.settings)


def get_engine(request: Request) -> Engine:
    """The database engine."""
    return cast(Engine, request.app.state.engine)


def get_db(request: Request) -> Iterator[Session]:
    """A database session for the duration of one request."""
    factory = cast(sessionmaker[Session], request.app.state.session_factory)
    with factory() as session:
        yield session


def get_storage(request: Request) -> StorageBackend:
    """The configured storage backend."""
    return cast(StorageBackend, request.app.state.storage)


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
EngineDep = Annotated[Engine, Depends(get_engine)]
DbSession = Annotated[Session, Depends(get_db)]
StorageDep = Annotated[StorageBackend, Depends(get_storage)]
