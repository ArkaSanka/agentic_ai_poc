"""Aggregates all eval suites' scores into docs/EVALS.md.

Usage: python -m ai_engine.evals.report
"""

import json
import os
from datetime import UTC, datetime

from ai_engine.evals import (
    test_prompt_injection_eval,
    test_rag_eval,
    test_router_eval,
    test_safety_eval,
    test_text_to_sql_eval,
)

OUTPUT_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "docs", "EVALS.md"
)


def _format_row(result: dict) -> str:
    if result.get("skipped"):
        return f"| {result['suite']} | skipped | — | — | {result['reason']} |"
    status = "PASS" if result["pass_rate"] >= result["threshold"] else "FAIL"
    tolerance = "zero-tolerance" if result.get("zero_tolerance") else f"≥{result['threshold']:.0%}"
    return (
        f"| {result['suite']} | {status} | {result['passed']}/{result['total']} "
        f"({result['pass_rate']:.0%}) | {tolerance} | — |"
    )


def main() -> None:
    results = [
        test_router_eval.score(),
        test_rag_eval.score(),
        test_text_to_sql_eval.score(),
        test_safety_eval.score(),
        test_prompt_injection_eval.score(),
    ]

    lines = [
        "# Eval Results",
        "",
        f"Generated: {datetime.now(UTC).isoformat()}",
        "",
        "| Suite | Status | Score | Threshold | Notes |",
        "|---|---|---|---|---|",
    ]
    lines.extend(_format_row(r) for r in results)
    lines.append("")
    lines.append("Re-run: `pytest ai_engine/evals` (router/RAG/SQL/prompt-injection suites")
    lines.append("require `OPENAI_API_KEY`; safety eval is always live).")
    lines.append("")

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        f.write("\n".join(lines))

    with open(OUTPUT_PATH + ".json", "w") as f:
        json.dump(results, f, indent=2)

    print(f"Wrote {OUTPUT_PATH}")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
