import hmac
import os

from fastapi import Depends, Header, HTTPException
from sqlmodel import Session

from app.db import get_session
from app.models import User

# Shared-secret bearer auth — adequate for this portfolio's single-tenant
# scope. A real multi-tenant deployment would swap this for OAuth2/JWT with
# per-client credentials (see docs/adr/ for the tradeoff).
API_KEY = os.environ.get("BACKEND_API_KEY", "")

_redis_client = None


def _get_redis_client():
    global _redis_client
    if _redis_client is None:
        from cache.redis_client import build_redis_client

        _redis_client = build_redis_client()
    return _redis_client


def require_api_key(authorization: str | None = Header(default=None)) -> None:
    if not API_KEY:
        return  # auth disabled when no key is configured (e.g. local dev)

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing or malformed Authorization header")

    token = authorization.removeprefix("Bearer ")
    if not hmac.compare_digest(token, API_KEY):
        raise HTTPException(status_code=401, detail="invalid API key")


def get_current_user(
    authorization: str | None = Header(default=None),
    session: Session = Depends(get_session),
) -> User:
    """Resolves the bearer token as a user session (see
    cache.redis_client.create_session) — distinct from require_api_key, which
    authenticates trusted internal services, not individual end users."""
    from cache.redis_client import resolve_session

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing or malformed Authorization header")

    token = authorization.removeprefix("Bearer ")
    user_id = resolve_session(_get_redis_client(), token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")

    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="invalid session")
    return user


def require_service_or_user(
    authorization: str | None = Header(default=None),
    session: Session = Depends(get_session),
) -> User | None:
    """Accepts either the shared service API key (returns None — trusted
    internal caller, e.g. mcp_server/temporal_worker acting on Slack's
    behalf, no per-user identity) or a valid user session (returns the
    User, for ownership checks). Preserves require_api_key's existing
    dev-mode bypass: no header and no API_KEY configured -> unrestricted."""
    from cache.redis_client import resolve_session

    if not authorization or not authorization.startswith("Bearer "):
        if not API_KEY:
            return None
        raise HTTPException(status_code=401, detail="missing or malformed Authorization header")

    token = authorization.removeprefix("Bearer ")
    if API_KEY and hmac.compare_digest(token, API_KEY):
        return None

    user_id = resolve_session(_get_redis_client(), token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="invalid API key or session")

    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="invalid session")
    return user
