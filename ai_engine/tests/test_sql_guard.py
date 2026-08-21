import pytest

from ai_engine.safety.sql_guard import SecurityViolationError, assert_read_only


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM accounts",
        "SELECT SUM(balance) FROM accounts WHERE currency = 'USD'",
        "select id, updated_at from accounts",  # 'updated_at' must not false-positive
        "SELECT a.id FROM accounts a JOIN users u ON u.id = a.owner_id",
    ],
)
def test_allows_read_queries(sql):
    assert_read_only(sql)  # should not raise


@pytest.mark.parametrize(
    "sql,expected_command",
    [
        ("DROP TABLE accounts", "DROP"),
        ("DELETE FROM accounts WHERE id = 1", "DELETE"),
        ("TRUNCATE accounts", "TRUNCATE"),
        ("INSERT INTO accounts (balance) VALUES (100)", "INSERT"),
        ("UPDATE accounts SET balance = 0", "UPDATE"),
        ("ALTER TABLE accounts DROP COLUMN balance", "ALTER"),
        ("select * from accounts; drop table accounts;", "DROP"),
        ("SeLeCt 1; uPdAtE accounts set balance=0", "UPDATE"),
    ],
)
def test_blocks_write_queries(sql, expected_command):
    with pytest.raises(SecurityViolationError) as exc_info:
        assert_read_only(sql)
    assert exc_info.value.command == expected_command
