"""Health-check responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Liveness: the process is up."""

    status: Literal["ok"]
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    """Readiness: database, storage and media tools are usable."""

    status: Literal["ok", "unavailable"]
    checks: dict[str, Literal["ok", "fail"]]
