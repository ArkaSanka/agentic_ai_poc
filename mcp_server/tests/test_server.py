import json

from mcp_server import server


class _FakeGraph:
    def __init__(self, result):
        self._result = result
        self.last_state = None

    def invoke(self, state):
        self.last_state = state
        return self._result


class _FakeRedis:
    """Minimal stand-in for the .get/.set surface load/save_conversation_history use."""

    def __init__(self):
        self._store: dict[str, str] = {}

    def get(self, key):
        return self._store.get(key)

    def set(self, key, value, ex=None):
        self._store[key] = value


def _seed_history(fake_redis, thread_id, history):
    fake_redis.set(f"conversation:{thread_id}", json.dumps(history))


def test_query_bank_intelligence_invokes_graph_and_shapes_response(monkeypatch):
    monkeypatch.setattr(server, "_redis_client", _FakeRedis())
    monkeypatch.setattr(
        server,
        "_graph",
        _FakeGraph(
            {
                "intent": "rag_documents",
                "response": "Max corporate loan threshold is $2,000,000.",
                "sources": ["loan_policy.md"],
                "history": [
                    {"role": "user", "content": "what is our loan threshold?"},
                    {
                        "role": "assistant",
                        "content": "Max corporate loan threshold is $2,000,000.",
                    },
                ],
            }
        ),
    )

    result = server.query_bank_intelligence(
        "what is our loan threshold?", thread_id="thread-1"
    )

    assert result == {
        "intent": "rag_documents",
        "response": "Max corporate loan threshold is $2,000,000.",
        "sources": ["loan_policy.md"],
    }
    assert server._graph.last_state == {
        "message": "what is our loan threshold?",
        "thread_id": "thread-1",
        "history": [],
    }


def test_query_bank_intelligence_loads_prior_history(monkeypatch):
    fake_redis = _FakeRedis()
    prior = [
        {"role": "user", "content": "what is our loan threshold?"},
        {"role": "assistant", "content": "Max corporate loan threshold is $2,000,000."},
    ]
    _seed_history(fake_redis, "thread-1", prior)
    monkeypatch.setattr(server, "_redis_client", fake_redis)
    monkeypatch.setattr(server, "_graph", _FakeGraph({"response": "and for personal loans?"}))

    server.query_bank_intelligence("and for personal loans?", thread_id="thread-1")

    assert server._graph.last_state["history"] == prior


def test_query_bank_intelligence_saves_returned_history(monkeypatch):
    fake_redis = _FakeRedis()
    monkeypatch.setattr(server, "_redis_client", fake_redis)
    new_history = [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
    ]
    monkeypatch.setattr(
        server, "_graph", _FakeGraph({"response": "hi there", "history": new_history})
    )

    server.query_bank_intelligence("hello", thread_id="thread-2")

    assert json.loads(fake_redis.get("conversation:thread-2")) == new_history


def test_query_bank_intelligence_defaults_thread_id(monkeypatch):
    monkeypatch.setattr(server, "_redis_client", _FakeRedis())
    monkeypatch.setattr(server, "_graph", _FakeGraph({"response": "ok"}))

    server.query_bank_intelligence("hello")

    assert server._graph.last_state["thread_id"] == "default"


def test_successful_transfer_sends_slack_alert(monkeypatch):
    sent = []
    monkeypatch.setattr(server, "send_transfer_alert", lambda tr: sent.append(tr))
    monkeypatch.setattr(
        server,
        "_graph",
        _FakeGraph(
            {
                "intent": "simplebank_service",
                "response": "Transferred.",
                "transfer_result": {"amount": 2500, "from_account_id": 10, "to_account_id": 11},
            }
        ),
    )

    server.query_bank_intelligence("transfer $25 from account 10 to account 11")

    assert sent == [{"amount": 2500, "from_account_id": 10, "to_account_id": 11}]


def test_non_transfer_intent_does_not_send_alert(monkeypatch):
    sent = []
    monkeypatch.setattr(server, "send_transfer_alert", lambda tr: sent.append(tr))
    monkeypatch.setattr(
        server, "_graph", _FakeGraph({"intent": "rag_documents", "response": "answer"})
    )

    server.query_bank_intelligence("what are your branch hours?")

    assert sent == []
