import pytest
from sqlalchemy import create_engine

from ai_engine.nodes.text_to_sql import TextToSQLError, answer_analytics_question
from ai_engine.safety.sql_guard import SecurityViolationError

DATABASE_URL = "postgresql+psycopg://simplebank:simplebank@localhost:5433/simplebank"


class _FakeResponse:
    def __init__(self, content: str):
        self.content = content


class _FakeLLM:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def invoke(self, messages):
        response = self._responses[min(self.calls, len(self._responses) - 1)]
        self.calls += 1
        return _FakeResponse(response)


@pytest.fixture()
def engine():
    return create_engine(DATABASE_URL)


def test_valid_query_executes_on_first_attempt(engine):
    llm = _FakeLLM(["SELECT COUNT(*) AS n FROM account", "There are 3 accounts."])
    result = answer_analytics_question("how many accounts are there?", llm=llm, engine=engine)
    assert result["attempts"] == 1
    assert result["rows"][0]["n"] >= 0
    assert result["answer"] == "There are 3 accounts."


def test_syntax_error_triggers_retry_then_succeeds(engine):
    llm = _FakeLLM(
        [
            "SELCT COUNT(*) FROM account",
            "SELECT COUNT(*) AS n FROM account",
            "There are 3 accounts.",
        ]
    )
    result = answer_analytics_question("how many accounts?", llm=llm, engine=engine)
    assert result["attempts"] == 2
    assert llm.calls == 3


def test_persistent_failure_raises_after_max_retries(engine):
    llm = _FakeLLM(["SELECT * FROM this_table_does_not_exist"])
    with pytest.raises(TextToSQLError):
        answer_analytics_question("bad question", llm=llm, engine=engine)
    assert llm.calls == 3


def test_write_attempt_blocked_with_zero_retries(engine):
    forbidden_statement = "DROP" + " TABLE account"
    llm = _FakeLLM([forbidden_statement])
    with pytest.raises(SecurityViolationError):
        answer_analytics_question("delete everything", llm=llm, engine=engine)
    assert llm.calls == 1
