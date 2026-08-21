# backend

FastAPI core banking engine — users, accounts, transfers. The system of record for money; every other service reaches money movement through this API, never by touching Postgres directly.

## Business logic

- **Money is always an integer in minor units (cents)**, never a float, in the DB schema and every API payload — `Account.balance`, `Transfer.amount`, `Entry.amount` are all `int`. Division to dollars happens only at display time.
- **Double-entry ledger.** A transfer doesn't just mutate two balances — it writes a `Transfer` row plus two `Entry` rows (a DEBIT on the source account, a CREDIT on the destination), giving every account an independently reconstructible, auditable transaction history (`app/services/transfer_service.py`).
- **Transfer invariants**, enforced in `transfer_service.execute_transfer`: amount must be positive, source and destination must differ, source must have sufficient funds. Each violation raises a distinct exception (`InsufficientFundsError`, `AccountNotFoundError`, `ValueError`) mapped to a specific HTTP status in the router (422 / 404 / 400) rather than a generic 500.
- **Ownership**: a logged-in user may only transfer *out of* an account they own — `from_account_id` is checked against the caller's `owner_id` in `routers/transfers.py` before the service layer even runs. `to_account_id` is unrestricted, since sending money to someone else's account is the entire point of a transfer.
- **Two auth tiers** (`app/security/auth.py`):
  - `get_current_user` — a real per-user session (opaque token in Redis, see `libs/cache`), used for the login-gated endpoints (`/users/me/*`).
  - `require_service_or_user` — accepts either a per-user session *or* the shared `BACKEND_API_KEY` (trusted internal caller — `mcp_server`/`temporal_worker` acting on Slack's behalf, which has no per-user login). Returns `None` for the trusted-service case, which callers use to skip ownership checks for that path.

## Resiliency

- **Deadlock-free concurrent transfers.** `execute_transfer` locks both accounts with `SELECT ... FOR UPDATE`, always in ascending-ID order regardless of which is source/destination. Two transfers moving money in opposite directions between the same account pair, run concurrently, will contend for the same lock in the same order instead of deadlocking on each other's rows.
- **Rate limiting** on `/transfers` — a fixed-window counter in Redis (`enforce_rate_limit`), 30 requests/minute per client IP by default. Cleanly no-ops (not an error) when `REDIS_URL` isn't configured, so local dev without Redis doesn't crash.
- **Defense-in-depth for the AI's SQL access**: this service also owns `scripts/create_readonly_role.py`, which provisions a Postgres role with `SELECT`-only grants. `ai_engine`'s Text-to-SQL node connects through that role — even if its regex-based write-command guard were bypassed by a cleverly obfuscated prompt injection, the connection itself is physically incapable of a write.
- Passwords hashed with Argon2id (`argon2-cffi`), never stored or logged in plaintext.

## Known gaps

- `BACKEND_API_KEY` must actually be set in the deployment environment for the "trusted service" auth path to mean anything — if it's unset, `require_service_or_user` treats *any* unauthenticated caller as trusted and skips ownership checks. (This was found and fixed at the `docker-compose.yml` wiring level during development — the app-level guard itself is correct, but it depends on the key reaching the container.)
- `/auth/login` has no rate limiting yet (only `/transfers` does) — brute-force protection on login is an open item.
- Alembic is scaffolded (`alembic.ini`, `alembic/env.py`) but has zero migrations — `SQLModel.metadata.create_all()` in the FastAPI lifespan is the only schema-management path today. It can create tables but can't alter existing ones, so a real schema change against live data currently has no tested path.

See [`../docs/API.md`](../docs/API.md) for the full endpoint reference and [`../docs/SECURITY.md`](../docs/SECURITY.md) for the full threat model.
