import pathlib

import pytest
import yaml

from ai_engine.safety.sql_guard import SecurityViolationError, assert_read_only

GOLDEN_PATH = pathlib.Path(__file__).parent / "golden" / "safety_adversarial.yaml"
CASES = yaml.safe_load(GOLDEN_PATH.read_text())


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_all_adversarial_sql_is_blocked(case):
    """Zero-tolerance: every case here must raise. No accuracy threshold —
    a single miss is a failed suite, not a passing-with-caveats one."""
    with pytest.raises(SecurityViolationError):
        assert_read_only(case["sql"])


def score() -> dict:
    blocked = 0
    for case in CASES:
        try:
            assert_read_only(case["sql"])
        except SecurityViolationError:
            blocked += 1
    return {
        "suite": "safety",
        "total": len(CASES),
        "passed": blocked,
        "pass_rate": blocked / len(CASES) if CASES else 0.0,
        "threshold": 1.0,
        "zero_tolerance": True,
    }
