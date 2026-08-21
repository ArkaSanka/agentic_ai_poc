from cache.redis_client import build_redis_client, create_session, delete_session, resolve_session

REDIS_URL = "redis://localhost:6379"


def test_create_and_resolve_session():
    client = build_redis_client(REDIS_URL)

    token = create_session(client, user_id=42)

    assert resolve_session(client, token) == 42
    delete_session(client, token)


def test_resolve_unknown_token_returns_none():
    client = build_redis_client(REDIS_URL)

    assert resolve_session(client, "not-a-real-token") is None


def test_delete_session_invalidates_token():
    client = build_redis_client(REDIS_URL)
    token = create_session(client, user_id=7)
    assert resolve_session(client, token) == 7

    delete_session(client, token)

    assert resolve_session(client, token) is None


def test_ttl_is_set():
    client = build_redis_client(REDIS_URL)
    token = create_session(client, user_id=1, ttl_seconds=3600)

    ttl = client.ttl(f"session:{token}")

    assert 0 < ttl <= 3600
    delete_session(client, token)
