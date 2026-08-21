# Backend API Reference

Base URL: `http://localhost:8000` (local) or behind nginx at `/api/` (EC2). Interactive OpenAPI docs are available at `/docs` when the backend is running.

All amounts are integer **minor units** (cents) — `2500` means $25.00. This avoids float rounding errors in balance arithmetic.

## Authentication

`POST /users` and `POST /transfers` require a bearer token when `BACKEND_API_KEY` is set:

```
Authorization: Bearer <BACKEND_API_KEY>
```

When `BACKEND_API_KEY` is unset (default local dev), these endpoints are open. `GET /accounts/{id}` is always unauthenticated — the frontend dashboard fetches it directly from the browser, where a shared secret can't safely live (see `docs/SECURITY.md`).

`POST /transfers` is additionally rate-limited to `RATE_LIMIT_PER_MINUTE` (default 30) requests/minute per client IP when `REDIS_URL` is configured; over the limit returns `429`.

## `GET /health`

No auth. Returns `{"status": "ok"}`. Used by Docker Compose healthchecks.

## `POST /users`

Creates a user and their first account in one call.

**Request**
```json
{
  "full_name": "Ada Lovelace",
  "email": "ada@example.com",
  "initial_deposit": 500000
}
```
`initial_deposit` is optional, defaults to `0`.

**Response `200`**
```json
{
  "user": {"id": 1, "full_name": "Ada Lovelace", "email": "ada@example.com", "is_active": true, "created_at": "..."},
  "account": {"id": 1, "owner_id": 1, "currency": "USD", "balance": 500000, "is_active": true, "created_at": "..."}
}
```

**Errors**: `409` if the email is already registered. `401` if auth is enabled and the token is missing/wrong.

## `GET /accounts/{account_id}`

**Response `200`**
```json
{
  "account": {"id": 1, "owner_id": 1, "currency": "USD", "balance": 500000, "is_active": true, "created_at": "..."},
  "ledger": [
    {"id": 1, "account_id": 1, "transfer_id": 1, "direction": "credit", "amount": 2500, "created_at": "..."}
  ]
}
```

**Errors**: `404` if the account doesn't exist.

## `POST /transfers`

Atomically moves money between two accounts. Both accounts are locked in deterministic (lowest-ID-first) order via `SELECT ... FOR UPDATE` to prevent deadlocks under concurrent transfers.

**Request**
```json
{
  "from_account_id": 1,
  "to_account_id": 2,
  "amount": 2500
}
```

**Response `200`**
```json
{"id": 1, "from_account_id": 1, "to_account_id": 2, "amount": 2500}
```

**Errors**:
- `400` — `amount` not positive, or `from_account_id == to_account_id`
- `404` — either account doesn't exist
- `422` — insufficient funds in `from_account_id`
- `401` — auth enabled, missing/wrong token
- `429` — rate limit exceeded
