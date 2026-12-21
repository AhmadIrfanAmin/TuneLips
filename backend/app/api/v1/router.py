"""Assembles all v1 routers under ``/api/v1``."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import health, jobs, media, models, uploads, worker

API_V1_PREFIX = "/api/v1"
UPLOADS_PATH = f"{API_V1_PREFIX}/uploads"

api_router = APIRouter(prefix=API_V1_PREFIX)
api_router.include_router(health.router)
api_router.include_router(models.router)
api_router.include_router(uploads.router)
api_router.include_router(jobs.router)
api_router.include_router(media.router)
api_router.include_router(worker.router)
