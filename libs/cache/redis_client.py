import json
import os
import secrets

import redis

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")

STREAM_MAXLEN = 500
CONVERSATION_HISTORY_TTL_SECONDS = 60 * 60  # 1 hour of inactivity expires a thread's memory
MAX_HISTORY_TURNS_STORED = 20
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days


def build_redis_client(url: str | None = None) -> redis.Redis:
    return redis.from_url(url or REDIS_URL, decode_responses=True)


def stream_key_for_run(run_id: str) -> str:
    return f"run-progress:{run_id}"


def publish_progress(client: redis.Redis, run_id: str, event: dict) -> str:
    """XADDs a progress event to the run's stream, trimmed to STREAM_MAXLEN
    entries so a long-lived stream key doesn't grow unbounded."""
    key = stream_key_for_run(run_id)
    fields = {k: str(v) for k, v in event.items()}
    return client.xadd(key, fields, maxlen=STREAM_MAXLEN, approximate=True)


def ensure_consumer_group(client: redis.Redis, run_id: str, group: str) -> None:
    key = stream_key_for_run(run_id)
    try:
        client.xgroup_create(key, group, id="0", mkstream=True)
    except redis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def read_progress(
    client: redis.Redis,
    run_id: str,
    group: str,
    consumer: str,
    *,
    block_ms: int = 5000,
    count: int = 10,
) -> list[tuple[str, dict]]:
    """Reads and acks new entries for this consumer group. A consumer that
    reconnects with the same group name resumes cleanly — nothing published
    while it was gone is lost, unlike Pub/Sub."""
    key = stream_key_for_run(run_id)
    response = client.xreadgroup(group, consumer, {key: ">"}, count=count, block=block_ms)
    entries = []
    for _stream_key, messages in response or []:
        for entry_id, fields in messages:
            entries.append((entry_id, fields))
            client.xack(key, group, entry_id)
    return entries


def check_rate_limit(client: redis.Redis, key: str, *, limit: int, window_seconds: int) -> bool:
    """Fixed-window counter. Returns True if this call is under the limit
    (and counts it), False if the limit is already exceeded."""
    pipe = client.pipeline()
    pipe.incr(key)
    pipe.expire(key, window_seconds, nx=True)
    count, _ = pipe.execute()
    return count <= limit


def _conversation_key(thread_id: str) -> str:
    return f"conversation:{thread_id}"


def load_conversation_history(client: redis.Redis, thread_id: str) -> list[dict]:
    """Returns the stored [{"role": ..., "content": ...}, ...] turns for this
    thread, oldest first. Empty list if the thread has no history yet (or it
    expired — see CONVERSATION_HISTORY_TTL_SECONDS)."""
    raw = client.get(_conversation_key(thread_id))
    if not raw:
        return []
    return json.loads(raw)


def save_conversation_history(client: redis.Redis, thread_id: str, history: list[dict]) -> None:
    """Persists the thread's history, trimmed to the most recent
    MAX_HISTORY_TURNS_STORED turns, and refreshes the inactivity TTL."""
    trimmed = history[-MAX_HISTORY_TURNS_STORED:]
    client.set(
        _conversation_key(thread_id),
        json.dumps(trimmed),
        ex=CONVERSATION_HISTORY_TTL_SECONDS,
    )


def _session_key(token: str) -> str:
    return f"session:{token}"


def create_session(client: redis.Redis, user_id: int, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    """Issues a new opaque session token for user_id, storing it in Redis
    with a TTL, and returns the token."""
    token = secrets.token_urlsafe(32)
    client.set(_session_key(token), str(user_id), ex=ttl_seconds)
    return token


def resolve_session(client: redis.Redis, token: str) -> int | None:
    """Returns the user_id the token belongs to, or None if the token is
    missing/expired/invalid."""
    raw = client.get(_session_key(token))
    return int(raw) if raw is not None else None


def delete_session(client: redis.Redis, token: str) -> None:
    client.delete(_session_key(token))
