"""User records. The MVP has one local user, created on first use."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.security import LOCAL_USER_SUBJECT, Principal
from app.db.models import User

LOCAL_USER_ID = uuid.uuid5(uuid.NAMESPACE_URL, f"lipsync:{LOCAL_USER_SUBJECT}")


def ensure_user(db: Session, principal: Principal) -> uuid.UUID:
    """Return the user ID for ``principal``, creating the local user row if needed."""
    if principal.kind != "user":
        raise ValueError("only user principals own data")
    if db.get(User, LOCAL_USER_ID) is None:
        db.add(User(id=LOCAL_USER_ID, display_name="Local user"))
        db.commit()
    return LOCAL_USER_ID
