import hashlib
import hmac
import json
import time

import pytest

from mcp_server.slack.inbound import register_slack_routes

SECRET = "test-signing-secret"


class _FakeMCP:
    """Captures the handler @mcp.custom_route(...) would register on a real
    FastMCP instance, so it can be invoked directly in tests."""

    def __init__(self):
        self.routes = {}

    def custom_route(self, path, methods=None):
        def decorator(fn):
            self.routes[path] = fn
            return fn

        return decorator


class _FakeRequest:
    def __init__(self, body: bytes, headers: dict):
        self._body = body
        self.headers = headers

    async def body(self) -> bytes:
        return self._body

    async def json(self):
        return json.loads(self._body)


class _FakeGraph:
    """`.stream(state, stream_mode="updates")` yields one {node_name: output}
    dict per node, mirroring real LangGraph — a router step then a terminal
    step, so tests can assert on the intermediate progress update too."""

    def __init__(self, updates: list[dict]):
        self._updates = updates
        self.last_state = None

    def stream(self, state, stream_mode="updates"):
        self.last_state = state
        yield from self._updates


class _FakeRedis:
    def __init__(self):
        self._store: dict[str, str] = {}

    def get(self, key):
        return self._store.get(key)

    def set(self, key, value, ex=None):
        self._store[key] = value


def _seed_history(fake_redis, thread_key, history):
    fake_redis.set(f"conversation:{thread_key}", json.dumps(history))


class _FakeSlackClient:
    def __init__(self):
        self.posted = []
        self.updated = []
        self._next_ts = 9000

    def chat_postMessage(self, **kwargs):
        self._next_ts += 1
        ts = f"{self._next_ts}.000000"
        self.posted.append({**kwargs, "ts": ts})
        return {"ts": ts}

    def chat_update(self, **kwargs):
        self.updated.append(kwargs)


def _sign(body: bytes, timestamp: str) -> str:
    basestring = f"v0:{timestamp}:{body.decode()}"
    return "v0=" + hmac.new(SECRET.encode(), basestring.encode(), hashlib.sha256).hexdigest()


def _signed_request(payload: dict) -> _FakeRequest:
    body = json.dumps(payload).encode()
    timestamp = str(int(time.time()))
    signature = _sign(body, timestamp)
    return _FakeRequest(
        body, {"X-Slack-Request-Timestamp": timestamp, "X-Slack-Signature": signature}
    )


@pytest.fixture(autouse=True)
def _signing_secret(monkeypatch):
    monkeypatch.setattr("mcp_server.slack.inbound.SLACK_SIGNING_SECRET", SECRET)


@pytest.mark.asyncio
async def test_url_verification_challenge_echoed_back():
    mcp = _FakeMCP()
    graph = _FakeGraph([])
    register_slack_routes(mcp, graph, redis_client=_FakeRedis())

    request = _signed_request({"type": "url_verification", "challenge": "abc123"})
    response = await mcp.routes["/slack/events"](request)

    assert json.loads(response.body) == {"challenge": "abc123"}


@pytest.mark.asyncio
async def test_message_event_posts_placeholder_then_progress_then_final_answer():
    mcp = _FakeMCP()
    graph = _FakeGraph(
        [
            {"router": {"intent": "rag_documents"}},
            {
                "rag_documents": {
                    "response": "The threshold is $2,000,000.",
                    "history": [
                        {"role": "user", "content": "what is the loan threshold?"},
                        {"role": "assistant", "content": "The threshold is $2,000,000."},
                    ],
                }
            },
        ]
    )
    slack_client = _FakeSlackClient()
    register_slack_routes(mcp, graph, slack_client=slack_client, redis_client=_FakeRedis())

    request = _signed_request(
        {
            "type": "event_callback",
            "event_id": "Ev001",
            "event": {
                "type": "message",
                "channel": "C123",
                "ts": "1700000000.000100",
                "text": "what is the loan threshold?",
            },
        }
    )
    await mcp.routes["/slack/events"](request)

    assert graph.last_state["message"] == "what is the loan threshold?"
    assert graph.last_state["thread_id"] == "C123:1700000000.000100"

    # Placeholder posted immediately, in-thread.
    assert len(slack_client.posted) == 1
    assert slack_client.posted[0]["channel"] == "C123"
    assert slack_client.posted[0]["thread_ts"] == "1700000000.000100"

    # First edit is the intent-specific progress message, second is the final answer.
    assert len(slack_client.updated) == 2
    assert "Checking our policy documents" in slack_client.updated[0]["text"]
    assert "2,000,000" in slack_client.updated[1]["text"]
    assert slack_client.updated[0]["ts"] == slack_client.updated[1]["ts"] == slack_client.posted[0]["ts"]


@pytest.mark.asyncio
async def test_reply_within_existing_thread_uses_thread_ts_as_memory_key():
    mcp = _FakeMCP()
    graph = _FakeGraph([{"router": {"intent": "rag_documents"}}, {"rag_documents": {"response": "ok"}}])
    fake_redis = _FakeRedis()
    prior = [
        {"role": "user", "content": "what is the loan threshold?"},
        {"role": "assistant", "content": "The threshold is $2,000,000."},
    ]
    _seed_history(fake_redis, "C123:1700000000.000100", prior)
    register_slack_routes(mcp, graph, slack_client=_FakeSlackClient(), redis_client=fake_redis)

    request = _signed_request(
        {
            "type": "event_callback",
            "event_id": "Ev001b",
            "event": {
                "type": "message",
                "channel": "C123",
                "ts": "1700000005.000200",
                "thread_ts": "1700000000.000100",
                "text": "and for personal loans?",
            },
        }
    )
    await mcp.routes["/slack/events"](request)

    assert graph.last_state["thread_id"] == "C123:1700000000.000100"
    assert graph.last_state["history"] == prior


@pytest.mark.asyncio
async def test_history_is_saved_after_final_answer():
    mcp = _FakeMCP()
    new_history = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]
    graph = _FakeGraph(
        [{"router": {"intent": "rag_documents"}}, {"rag_documents": {"response": "hello", "history": new_history}}]
    )
    fake_redis = _FakeRedis()
    register_slack_routes(mcp, graph, slack_client=_FakeSlackClient(), redis_client=fake_redis)

    request = _signed_request(
        {
            "type": "event_callback",
            "event_id": "Ev001c",
            "event": {"type": "message", "channel": "C123", "ts": "1.1", "text": "hi"},
        }
    )
    await mcp.routes["/slack/events"](request)

    assert json.loads(fake_redis.get("conversation:C123:1.1")) == new_history


@pytest.mark.asyncio
async def test_bot_messages_are_ignored():
    mcp = _FakeMCP()
    graph = _FakeGraph([{"router": {"intent": "rag_documents"}}])
    slack_client = _FakeSlackClient()
    register_slack_routes(mcp, graph, slack_client=slack_client, redis_client=_FakeRedis())

    request = _signed_request(
        {
            "type": "event_callback",
            "event_id": "Ev002",
            "event": {"type": "message", "channel": "C123", "bot_id": "B999", "text": "echo"},
        }
    )
    await mcp.routes["/slack/events"](request)

    assert graph.last_state is None
    assert slack_client.posted == []


@pytest.mark.asyncio
async def test_duplicate_event_id_is_not_reprocessed():
    mcp = _FakeMCP()
    graph = _FakeGraph([{"router": {"intent": "rag_documents"}}, {"rag_documents": {"response": "answer"}}])
    slack_client = _FakeSlackClient()
    register_slack_routes(mcp, graph, slack_client=slack_client, redis_client=_FakeRedis())

    payload = {
        "type": "event_callback",
        "event_id": "Ev003",
        "event": {"type": "message", "channel": "C123", "ts": "1.1", "text": "hi"},
    }

    await mcp.routes["/slack/events"](_signed_request(payload))
    await mcp.routes["/slack/events"](_signed_request(payload))

    assert len(slack_client.posted) == 1  # not double-replied


@pytest.mark.asyncio
async def test_invalid_signature_returns_401():
    mcp = _FakeMCP()
    graph = _FakeGraph([])
    register_slack_routes(mcp, graph, redis_client=_FakeRedis())

    body = json.dumps({"type": "url_verification", "challenge": "x"}).encode()
    request = _FakeRequest(
        body, {"X-Slack-Request-Timestamp": str(int(time.time())), "X-Slack-Signature": "v0=bad"}
    )
    response = await mcp.routes["/slack/events"](request)

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_successful_transfer_sends_slack_alert(monkeypatch):
    sent_alerts = []
    monkeypatch.setattr(
        "mcp_server.slack.inbound.send_transfer_alert",
        lambda transfer_result: sent_alerts.append(transfer_result),
    )

    mcp = _FakeMCP()
    graph = _FakeGraph(
        [
            {"router": {"intent": "simplebank_service"}},
            {
                "simplebank_service": {
                    "response": "Transferred $25.00 from account 10 to account 11.",
                    "transfer_result": {
                        "amount": 2500,
                        "from_account_id": 10,
                        "to_account_id": 11,
                    },
                }
            },
        ]
    )
    register_slack_routes(mcp, graph, slack_client=_FakeSlackClient(), redis_client=_FakeRedis())

    request = _signed_request(
        {
            "type": "event_callback",
            "event_id": "Ev004",
            "event": {
                "type": "message",
                "channel": "C123",
                "ts": "1.1",
                "text": "transfer $25 from account 10 to account 11",
            },
        }
    )
    await mcp.routes["/slack/events"](request)

    assert sent_alerts == [{"amount": 2500, "from_account_id": 10, "to_account_id": 11}]
