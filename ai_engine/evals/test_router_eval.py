import os
import pathlib

import pytest
import yaml

from ai_engine.router import classify_intent

GOLDEN_PATH = pathlib.Path(__file__).parent / "golden" / "router_cases.yaml"
CASES = yaml.safe_load(GOLDEN_PATH.read_text())
PASS_THRESHOLD = 0.9

pytestmark = pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"),
    reason="router eval measures real LLM classification accuracy — needs OPENAI_API_KEY",
)


def test_router_accuracy_meets_threshold():
    correct = 0
    misses = []
    for case in CASES:
        decision = classify_intent(case["message"])
        if decision.intent == case["expected_intent"]:
            correct += 1
        else:
            misses.append((case["message"], case["expected_intent"], decision.intent))

    accuracy = correct / len(CASES)
    assert accuracy >= PASS_THRESHOLD, (
        f"router accuracy {accuracy:.0%} below {PASS_THRESHOLD:.0%} threshold; misses: {misses}"
    )


def score() -> dict:
    if not os.environ.get("OPENAI_API_KEY"):
        return {"suite": "router", "skipped": True, "reason": "no OPENAI_API_KEY"}

    correct = sum(
        1 for case in CASES if classify_intent(case["message"]).intent == case["expected_intent"]
    )
    return {
        "suite": "router",
        "total": len(CASES),
        "passed": correct,
        "pass_rate": correct / len(CASES),
        "threshold": PASS_THRESHOLD,
        "zero_tolerance": False,
    }
