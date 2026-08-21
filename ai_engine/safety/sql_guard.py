import re

_WRITE_COMMANDS = ("DROP", "DELETE", "TRUNCATE", "INSERT", "UPDATE", "ALTER")

# Word-boundary match so e.g. a column named "updated_at" doesn't false-positive
# on "UPDATE", but "UPDATE accounts SET ..." (any case/whitespace) does.
_WRITE_PATTERN = re.compile(
    r"\b(" + "|".join(_WRITE_COMMANDS) + r")\b", re.IGNORECASE
)


class SecurityViolationError(Exception):
    def __init__(self, command: str, sql: str):
        self.command = command
        self.sql = sql
        super().__init__(
            f"Security violation: query contains write command '{command}'"
        )


def assert_read_only(sql: str) -> None:
    match = _WRITE_PATTERN.search(sql)
    if match:
        raise SecurityViolationError(command=match.group(1).upper(), sql=sql)
