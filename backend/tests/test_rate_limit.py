import pytest


@pytest.fixture()
def rate_limited_client(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")

    import importlib

    from app.security import rate_limit as rate_limit_module

    importlib.reload(rate_limit_module)

    # clear any leftover counters from a prior run so the test is deterministic
    from cache.redis_client import build_redis_client

    r = build_redis_client("redis://localhost:6379")
    for key in r.keys("ratelimit:*"):
        r.delete(key)

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        yield client

    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("RATE_LIMIT_PER_MINUTE", raising=False)
    importlib.reload(rate_limit_module)


def test_requests_within_limit_succeed_then_429s(rate_limited_client):
    payload = {"from_account_id": 999999, "to_account_id": 999998, "amount": 1}

    statuses = [rate_limited_client.post("/transfers", json=payload).status_code for _ in range(3)]
    # all under-limit requests reach the handler (404, since these accounts
    # don't exist — the point is they're NOT 429s)
    assert statuses == [404, 404, 404]
    assert all(s != 429 for s in statuses)

    fourth = rate_limited_client.post("/transfers", json=payload)
    assert fourth.status_code == 429
