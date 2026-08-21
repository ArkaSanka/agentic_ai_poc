"""Creates a Postgres role with SELECT-only privileges, for the Text-to-SQL
node to connect through — a structural backstop to the regex safety guard.
Even if the regex were bypassed, a write statement still can't execute.

Usage: python -m scripts.create_readonly_role
"""

import os

import psycopg
from psycopg import sql

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://simplebank:simplebank@localhost:5432/simplebank"
)
READONLY_DB_USER = os.environ.get("READONLY_DB_USER", "simplebank_readonly")
READONLY_DB_PASSWORD = os.environ.get("READONLY_DB_PASSWORD", "change_me_readonly")


def main() -> None:
    admin_url = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(admin_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READONLY_DB_USER,))
            role_ident = sql.Identifier(READONLY_DB_USER)
            # CREATE/ALTER ROLE's PASSWORD clause takes a SQL literal, not a
            # query parameter — sql.Literal() still escapes it safely.
            password_literal = sql.Literal(READONLY_DB_PASSWORD)

            if cur.fetchone() is None:
                cur.execute(
                    sql.SQL(
                        "CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
                    ).format(role_ident, password_literal)
                )
            else:
                cur.execute(
                    sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                        role_ident, password_literal
                    )
                )

            cur.execute(sql.SQL("GRANT CONNECT ON DATABASE simplebank TO {}").format(role_ident))
            cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role_ident))
            cur.execute(
                sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(role_ident)
            )
            cur.execute(
                sql.SQL(
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO {}"
                ).format(role_ident)
            )

    print(f"Read-only role '{READONLY_DB_USER}' ready with SELECT-only privileges.")


if __name__ == "__main__":
    main()
