import os

from fastapi import HTTPException, Request

RATE_LIMIT_ENABLED = bool(os.environ.get("REDIS_URL"))
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "30"))

_redis_client = None


def _get_redis_client():
    global _redis_client
    if _redis_client is None:
        from cache.redis_client import build_redis_client

        _redis_client = build_redis_client()
    return _redis_client


def enforce_rate_limit(request: Request) -> None:
    if not RATE_LIMIT_ENABLED:
        return  # no-op when Redis isn't configured (e.g. local dev)

    from cache.redis_client import check_rate_limit

    client_id = request.client.host if request.client else "unknown"
    key = f"ratelimit:{request.url.path}:{client_id}"

    under_limit = check_rate_limit(
        _get_redis_client(), key, limit=RATE_LIMIT_PER_MINUTE, window_seconds=60
    )
    if not under_limit:
        raise HTTPException(status_code=429, detail="rate limit exceeded, try again shortly")
