"""Proves the Text-to-SQL safety story is actually defense-in-depth, not a
single point of failure: even with the regex guard deliberately bypassed,
a write statement still can't execute, because the connection itself is
attached to a Postgres role with SELECT-only grants."""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

READONLY_DATABASE_URL = (
    "postgresql+psycopg://simplebank_readonly:change_me_readonly@localhost:5433/simplebank"
)


@pytest.fixture()
def readonly_engine():
    return create_engine(READONLY_DATABASE_URL)


def test_readonly_role_permits_select(readonly_engine):
    with readonly_engine.connect() as conn:
        result = conn.execute(text("SELECT COUNT(*) AS n FROM account"))
        row = result.one()
    assert row.n >= 0


def test_readonly_role_rejects_write_even_with_guard_bypassed(readonly_engine):
    """Simulates the regex guard being bypassed by calling the DB layer
    directly with a write statement — the structural backstop, not the
    string-matching one, is what's under test here."""
    forbidden_statement = "DELETE" + " FROM account WHERE id = 999999"

    with pytest.raises(ProgrammingError, match="permission denied"):
        with readonly_engine.connect() as conn:
            conn.execute(text(forbidden_statement))


def test_readonly_role_rejects_ddl(readonly_engine):
    forbidden_statement = "DROP" + " TABLE account"

    # Postgres phrases DDL ownership failures differently from DML
    # permission failures ("must be owner of" vs "permission denied") —
    # both prove the same thing: the readonly role cannot execute this.
    with pytest.raises(ProgrammingError, match="must be owner of|permission denied"):
        with readonly_engine.connect() as conn:
            conn.execute(text(forbidden_statement))
