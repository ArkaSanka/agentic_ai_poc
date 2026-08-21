import os
import pathlib

import pytest
import yaml
from sqlalchemy import create_engine, text

from ai_engine.nodes.text_to_sql import answer_analytics_question

GOLDEN_PATH = pathlib.Path(__file__).parent / "golden" / "text_to_sql_cases.yaml"
CASES = yaml.safe_load(GOLDEN_PATH.read_text())
PASS_THRESHOLD = 1.0  # exact-match correctness, not judged — no reason to tolerate misses
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://simplebank:simplebank@localhost:5433/simplebank"
)

pytestmark = pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"),
    reason="Text-to-SQL eval measures real LLM query generation — needs OPENAI_API_KEY",
)


def _reference_result(engine, sql: str):
    with engine.connect() as conn:
        return [dict(row._mapping) for row in conn.execute(text(sql))]


def _evaluate() -> list[dict]:
    engine = create_engine(DATABASE_URL)
    results = []
    for case in CASES:
        generated = answer_analytics_question(case["question"], engine=engine)
        reference = _reference_result(engine, case["reference_sql"])
        results.append(
            {
                "question": case["question"],
                "passed": generated["rows"] == reference,
                "generated_sql": generated["sql"],
                "generated_rows": generated["rows"],
                "reference_rows": reference,
            }
        )
    return results


def test_generated_sql_matches_reference_result():
    results = _evaluate()
    failures = [r for r in results if not r["passed"]]
    assert not failures, f"Text-to-SQL mismatches: {failures}"


def score() -> dict:
    if not os.environ.get("OPENAI_API_KEY"):
        return {"suite": "text_to_sql", "skipped": True, "reason": "no OPENAI_API_KEY"}

    results = _evaluate()
    passed = sum(r["passed"] for r in results)
    return {
        "suite": "text_to_sql",
        "total": len(results),
        "passed": passed,
        "pass_rate": passed / len(results),
        "threshold": PASS_THRESHOLD,
        "zero_tolerance": True,
    }
