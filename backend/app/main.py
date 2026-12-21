"""Application factory.

Run with: ``uvicorn app.main:create_app --factory``. There is no module-level ``app``, so
importing this module has no side effects (no settings read, no database opened).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.router import API_V1_PREFIX, UPLOADS_PATH, api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.core.upload_limit import UploadLimitMiddleware
from app.db.session import create_db_engine, create_session_factory
from app.storage.local import LocalStorage

logger = get_logger("app.main")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a fully wired FastAPI application."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    engine = create_db_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "startup",
            version=__version__,
            environment=settings.environment,
            enabled_models=settings.enabled_models,
            database=engine.dialect.name,
        )
        yield
        engine.dispose()
        logger.info("shutdown")

    docs = settings.api_docs_enabled
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        openapi_url=f"{API_V1_PREFIX}/openapi.json" if docs else None,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.storage = LocalStorage(settings.storage_root)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(
        UploadLimitMiddleware,
        path=UPLOADS_PATH,
        max_body_bytes=max(settings.max_video_bytes, settings.max_audio_bytes),
    )
    app.add_middleware(RequestContextMiddleware)  # outermost: also covers CORS preflights
    register_exception_handlers(app)
    app.include_router(api_router)
    return app
