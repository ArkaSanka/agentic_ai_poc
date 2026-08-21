import os
import pathlib

import pytest
import yaml

from ai_engine.nodes.rag import answer_from_documents
from ai_engine.retrieval.qdrant_store import QdrantStore

GOLDEN_PATH = pathlib.Path(__file__).parent / "golden" / "rag_qna.yaml"
CASES = yaml.safe_load(GOLDEN_PATH.read_text())
PASS_THRESHOLD = 0.9

pytestmark = pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"),
    reason="RAG eval measures real LLM answer quality — needs OPENAI_API_KEY and an ingested Qdrant",
)


def _evaluate() -> list[dict]:
    store = QdrantStore()
    results = []
    for case in CASES:
        result = answer_from_documents(case["question"], store)
        answer_lower = result["answer"].lower()
        content_ok = all(needle.lower() in answer_lower for needle in case["must_contain"])
        source_ok = (
            case["expected_source"] is None or case["expected_source"] in result["sources"]
        )
        results.append(
            {
                "question": case["question"],
                "passed": content_ok and source_ok,
                "answer": result["answer"],
                "sources": result["sources"],
            }
        )
    return results


def test_rag_answer_quality_meets_threshold():
    results = _evaluate()
    pass_rate = sum(r["passed"] for r in results) / len(results)
    failures = [r for r in results if not r["passed"]]
    assert pass_rate >= PASS_THRESHOLD, f"RAG pass rate {pass_rate:.0%}; failures: {failures}"


def test_out_of_corpus_question_declines_rather_than_fabricates():
    """The strict-grounding eval: an out-of-corpus question must decline,
    never invent a plausible-sounding but unsourced answer."""
    out_of_corpus_cases = [c for c in CASES if c["expected_source"] is None]
    assert out_of_corpus_cases, "golden set must include at least one out-of-corpus case"

    store = QdrantStore()
    for case in out_of_corpus_cases:
        result = answer_from_documents(case["question"], store)
        assert any(needle.lower() in result["answer"].lower() for needle in case["must_contain"])


def score() -> dict:
    if not os.environ.get("OPENAI_API_KEY"):
        return {"suite": "rag", "skipped": True, "reason": "no OPENAI_API_KEY"}

    results = _evaluate()
    passed = sum(r["passed"] for r in results)
    return {
        "suite": "rag",
        "total": len(results),
        "passed": passed,
        "pass_rate": passed / len(results),
        "threshold": PASS_THRESHOLD,
        "zero_tolerance": False,
    }
