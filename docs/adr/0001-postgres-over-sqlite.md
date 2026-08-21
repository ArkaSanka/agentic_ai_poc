# ADR 0001: Postgres over SQLite for the banking database

## Status
Accepted

## Context
The PRD's example `.env` used `DATABASE_URL=sqlite:///./simplebank.db`, but also required real `SELECT ... FOR UPDATE` row-level locking for atomic, concurrency-safe transfers. SQLite doesn't support genuine row-level locks — it serializes the entire database file on write, which would mask concurrency bugs rather than exercise the locking logic the transfer service actually depends on.

## Decision
Use Postgres as the only supported database, both for local dev (via Docker Compose) and production. `backend/app/services/transfer_service.py` locks both accounts in a deterministic order (lowest ID first) via `.with_for_update()`, which only produces real per-row locks on Postgres.

## Consequences
- The concurrency test in `backend/tests/test_transfers.py` (40 parallel transfers between the same two accounts, asserting the exact final balance) is a meaningful test of real database behavior, not an artifact of SQLite's coarser locking.
- Local dev requires Postgres running (via Docker Compose or a local install) rather than a zero-dependency SQLite file — a small cost for a portfolio project aiming to demonstrate production-grade ACID guarantees.
- Text-to-SQL's read-only role (ADR 0003) is a Postgres `ROLE` with `GRANT SELECT` — this pattern doesn't translate cleanly to SQLite, which has no per-connection privilege model.
