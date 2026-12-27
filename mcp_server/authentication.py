from contextvars import ContextVar
from typing import Optional, Tuple
from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.auth.security import get_user_from_token
from backend.app.models.models import User, UserProfile

bearer_token_ctx: ContextVar[Optional[str]] = ContextVar("mcp_bearer_token", default=None)


class MCPAuthError(Exception):
    pass


def authenticate_bearer_header(auth_header: str | None, db: Session) -> Tuple[User, UserProfile]:
    if not auth_header or not auth_header.lower().startswith("bearer "):
        raise MCPAuthError("Missing or invalid Authorization: Bearer <token> header.")
    token = auth_header.split(" ", 1)[1].strip()
    if not token:
        raise MCPAuthError("Empty Bearer token.")
    try:
        user = get_user_from_token(token, db)
    except HTTPException as exc:
        raise MCPAuthError(str(exc.detail))

    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    if not profile:
        raise MCPAuthError("User profile not found.")
    return user, profile
