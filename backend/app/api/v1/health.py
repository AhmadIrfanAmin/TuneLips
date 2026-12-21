"""Health endpoints. They need no authentication and reveal nothing internal."""

from __future__ import annotations

from fastapi import APIRouter, Response

from app import __version__
from app.api.deps import EngineDep, SettingsDep, StorageDep
from app.schemas.health import HealthResponse, ReadinessResponse
from app.services.health import run_readiness_checks

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness check")
def health(settings: SettingsDep) -> HealthResponse:
    """Returns 200 while the process is running."""
    return HealthResponse(status="ok", version=__version__, environment=settings.environment)


@router.get(
    "/health/ready",
    summary="Readiness check",
    responses={503: {"model": ReadinessResponse, "description": "A dependency is unavailable"}},
)
def ready(
    response: Response, settings: SettingsDep, engine: EngineDep, storage: StorageDep
) -> ReadinessResponse:
    """Returns 200 when the database, storage and ffmpeg tools are usable, otherwise 503."""
    results = run_readiness_checks(engine, storage, settings)
    healthy = all(results.values())
    if not healthy:
        response.status_code = 503
    return ReadinessResponse(
        status="ok" if healthy else "unavailable",
        checks={name: "ok" if passed else "fail" for name, passed in results.items()},
    )
