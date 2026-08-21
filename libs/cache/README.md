# libs/cache

Shared Redis client, used by `backend`, `mcp_server`, and `temporal_worker` — sessions, conversation history, progress streaming, and rate limiting all live here as one thin module rather than being reimplemented per service.

## What it does

- **Sessions** (`create_session`/`resolve_session`/`delete_session`) — opaque `secrets.token_urlsafe(32)` tokens stored as `session:<token>` → `user_id`, 7-day TTL. Login issues one, logout deletes it.
- **Conversation history** (`load_conversation_history`/`save_conversation_history`) — a JSON-encoded list of `{role, content}` turns per `thread_id`, trimmed to the most recent `MAX_HISTORY_TURNS_STORED` (20) turns on every save, with a 1-hour inactivity TTL.
- **Progress streaming** (`publish_progress`/`ensure_consumer_group`/`read_progress`) — Redis Streams (`run-progress:<run_id>`), trimmed to `STREAM_MAXLEN` (500) entries. Consumer-group based reads (`XREADGROUP`/`XACK`), not Pub/Sub — a reconnecting consumer resumes from where it left off instead of losing whatever was published while disconnected.
- **Rate limiting** (`check_rate_limit`) — a fixed-window counter: `INCR` the key, `EXPIRE ... NX` on first increment only, compare against the limit.

## Resiliency

- **Bounded memory footprint everywhere**: conversation history is capped per-thread (20 turns) and TTL'd (1 hour idle), progress streams are capped per-run (500 entries), sessions expire (7 days). Nothing here grows unbounded even under sustained load.
- **`EXPIRE ... NX`** on the rate-limit key ensures the window's TTL is only set once, on the first request in a window — a later request in the same window can't accidentally reset the countdown.
