# ADR 0003: SQL safety as defense in depth, not a single regex

## Status
Accepted

## Context
The PRD required a "string sanitation routine" blocking `DROP`/`DELETE`/`TRUNCATE`/`INSERT`/`UPDATE`/`ALTER` before executing any LLM-generated SQL. A regex/keyword blocklist alone is a string-matching layer that could, in principle, be bypassed by obfuscation (comments, encoding, unusual casing/whitespace) that a future model version or adversarial prompt might produce.

## Decision
Two independent layers:
1. `ai_engine/safety/sql_guard.py` — a word-boundary regex blocklist, checked before every dry-run/execute. Zero tolerance: any match raises `SecurityViolationError` immediately, no retry.
2. A Postgres role (`simplebank_readonly`, created by `backend/scripts/create_readonly_role.py`) with `GRANT SELECT` only, that the Text-to-SQL node connects through via `READONLY_DATABASE_URL`. Even if the regex layer were bypassed, the connection is physically incapable of executing a write — Postgres rejects it with `permission denied` (DML) or `must be owner of` (DDL).

## Consequences
- `ai_engine/tests/test_defense_in_depth.py` proves the second layer independently: it calls a write statement through the readonly connection directly (simulating a bypassed regex) and asserts Postgres itself rejects it — not just that the regex catches it.
- Extra deployment step: the readonly role must be created once per environment before the Text-to-SQL node can run (`python -m scripts.create_readonly_role`, documented in `docs/RUNBOOK.md`).
- The regex layer is still valuable on its own: it fails fast (no DB round-trip) and produces a clearer error message than a raw Postgres permission error would.
