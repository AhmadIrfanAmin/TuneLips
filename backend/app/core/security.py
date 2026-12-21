"""Authentication dependencies.

MVP: one user, authenticated by a bearer token from ``LIPSYNC_API_TOKEN``. GPU workers get
their own tokens in Stage 3. The :class:`Principal` returned here is what services check
ownership against, so swapping in real user accounts later does not change call sites.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import SettingsDep
from app.core.errors import UnauthorizedError

LOCAL_USER_SUBJECT = "local-user"

_bearer = HTTPBearer(auto_error=False, description="API access token")


@dataclass(frozen=True)
class Principal:
    """The authenticated caller."""

    subject: str
    kind: Literal["user", "worker"]


def require_user(
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    """Require a valid user bearer token. Uses a constant-time comparison."""
    if credentials is None:
        raise UnauthorizedError("Missing bearer token.")
    expected = settings.api_token.get_secret_value().encode()
    if not hmac.compare_digest(credentials.credentials.encode(), expected):
        raise UnauthorizedError("Invalid token.")
    return Principal(subject=LOCAL_USER_SUBJECT, kind="user")


CurrentUser = Annotated[Principal, Depends(require_user)]
