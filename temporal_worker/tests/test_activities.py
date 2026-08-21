import redis

from temporal_worker import activities
from cache.redis_client import build_redis_client, ensure_consumer_group, read_progress

REDIS_URL = "redis://localhost:6379"


class _FakeGraph:
    """Mimics a compiled LangGraph's .stream(state, stream_mode='updates')
    generator without needing OPENAI_API_KEY/Qdrant/etc."""

    def stream(self, state, stream_mode="updates"):
        yield {"router": {"intent": "rag_documents"}}
        yield {"rag_documents": {"response": "Max loan threshold is $2,000,000.", "sources": ["loan_policy.md"]}}


def test_activity_streams_node_updates_to_redis_and_returns_final_state(monkeypatch):
    monkeypatch.setattr(activities, "_graph", _FakeGraph())
    monkeypatch.setenv("REDIS_URL", REDIS_URL)

    run_id = "test-run-1"
    client = build_redis_client(REDIS_URL)
    client.delete(f"run-progress:{run_id}")

    result = activities.run_bank_assistant_graph(
        "what is our loan threshold?", "thread-1", run_id
    )

    assert result["intent"] == "rag_documents"
    assert "2,000,000" in result["response"]

    # every node completion (plus the final __complete__ marker) should have
    # landed in the run's Redis Stream, in order, for a late consumer to read.
    ensure_consumer_group(client, run_id, group="test-group")
    entries = read_progress(client, run_id, group="test-group", consumer="c1", block_ms=100)

    nodes_seen = [fields["node"] for _id, fields in entries]
    assert nodes_seen == ["router", "rag_documents", "__complete__"]

    client.delete(f"run-progress:{run_id}")
