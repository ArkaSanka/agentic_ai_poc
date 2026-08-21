from qdrant_client import QdrantClient

from ai_engine.retrieval.qdrant_store import QdrantStore

_KEYWORDS = ["loan", "threshold", "hours", "branch", "password", "wire"]


def _fake_embed(texts):
    """Deterministic bag-of-keywords vector — no OpenAI call needed. Documents
    sharing keywords end up closer in cosine space, which is all this test
    needs to prove ingest + search actually round-trips correctly."""
    vectors = []
    for text in texts:
        lower = text.lower()
        vectors.append([float(lower.count(kw)) for kw in _KEYWORDS])
    return vectors


def test_upsert_and_search_returns_most_relevant_doc():
    client = QdrantClient(url="http://localhost:6333")
    store = QdrantStore(
        client=client,
        collection_name="test_policy_docs",
        embed_fn=_fake_embed,
        vector_size=len(_KEYWORDS),
    )
    client.delete_collection("test_policy_docs")

    store.upsert_documents(
        chunks=[
            "The maximum corporate loan threshold is $2,000,000 per fiscal year.",
            "Branch hours are 9am to 5pm, Monday through Friday.",
            "Never share your password with anyone, including bank staff.",
        ],
        sources=["loan_policy.md", "branch_hours.md", "security_guidelines.md"],
    )

    results = store.search("what is our corporate loan threshold policy", top_k=1)

    assert len(results) == 1
    assert results[0]["source"] == "loan_policy.md"
    assert "2,000,000" in results[0]["text"]

    client.delete_collection("test_policy_docs")
