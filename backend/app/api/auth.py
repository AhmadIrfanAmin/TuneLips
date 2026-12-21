"""Authentication dependencies that need the database: the current user ID and GPU workers."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import DbSession
from app.core.errors import UnauthorizedError
from app.core.security import CurrentUser
from app.db.models import Worker
from app.services import users, worker_jobs

_worker_bearer = HTTPBearer(auto_error=False, description="GPU worker token")


def current_user_id(principal: CurrentUser, db: DbSession) -> uuid.UUID:
    """The authenticated user's ID (creates the local user on first use)."""
    return users.ensure_user(db, principal)


def current_worker(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_worker_bearer)],
) -> Worker:
    """Require a valid GPU worker token."""
    if credentials is None:
        raise UnauthorizedError("Missing worker token.")
    worker = worker_jobs.authenticate(db, credentials.credentials)
    if worker is None:
        raise UnauthorizedError("Invalid worker token.")
    return worker


CurrentUserId = Annotated[uuid.UUID, Depends(current_user_id)]
CurrentWorker = Annotated[Worker, Depends(current_worker)]
