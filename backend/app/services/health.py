"""Readiness checks for the backend's dependencies."""

from __future__ import annotations

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.core.logging import get_logger
from app.media.tools import tool_available
from app.storage.base import StorageBackend

logger = get_logger("app.health")


def check_database(engine: Engine) -> bool:
    """True if a trivial query succeeds."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("readiness_database_failed", error_type=type(exc).__name__)
        return False
    return True


def run_readiness_checks(
    engine: Engine, storage: StorageBackend, settings: Settings
) -> dict[str, bool]:
    """Run every readiness check. Results are booleans only and never reveal paths."""
    return {
        "database": check_database(engine),
        "storage": storage.healthcheck(),
        "ffmpeg": tool_available(settings.ffmpeg_binary),
        "ffprobe": tool_available(settings.ffprobe_binary),
    }
