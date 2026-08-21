# ai_engine

The LangGraph-routed banking assistant. A Python library, not a standalone service — `build_graph()` is imported directly by `temporal_worker` (CopilotKit chat path) and `mcp_server` (Slack path), which both run the exact same routing/business logic in-process.

## Business logic

`graph.py` compiles a 4-way `StateGraph`:

1. **Router** (`router.py`) — classifies the message into `rag_documents`, `text_to_sql`, `simplebank_service`, or `web_search` via structured LLM output.
2. **`simplebank_service`** sub-routes again (`classify_banking_action`) into `balance_lookup` or `transfer`:
   - **Balance lookup** resolves "my account" from the caller's `session_token` — auto-picks the account if the caller owns exactly one, asks which account if they own several, and asks for an explicit account ID if there's no session at all.
   - **Transfer** applies the same "my account" resolution to the *source* account only (the destination is always named explicitly in the message). A successful transfer's response includes the real transaction ID from the ledger, not just a confirmation sentence.
3. **RAG** (`nodes/rag.py`) — Qdrant similarity search over embedded policy docs. Strictly grounded: explicitly declines ("not covered in our policy documents") rather than guessing when retrieval is empty, and always cites the source document(s).
4. **Text-to-SQL** (`nodes/text_to_sql.py`) — generates a single `SELECT` statement against a fixed, minimal schema description, dry-runs it via `EXPLAIN`, self-corrects on syntax error (max 3 attempts), then executes over the **read-only** DB role (see `backend/`).
5. **Web search** (`nodes/web_search.py`) — Exa search + contents, same untrusted-data prompt framing as RAG.

Every node is wrapped in an injectable `GraphDependencies` dataclass — the whole graph, including every routing decision and error path, is unit-testable with fakes and needs no live LLM (`tests/test_graph.py`).

## Optimizations & resiliency

- **Defense-in-depth SQL safety** (`safety/sql_guard.py`): a word-boundary regex blocklist on write commands (`DROP`/`DELETE`/`TRUNCATE`/`INSERT`/`UPDATE`/`ALTER`) is the *first* layer, not the only one — the real guarantee is the read-only Postgres role the query actually executes against, so a regex bypass still can't mutate data.
- **Untrusted-data prompt framing.** RAG context, web search results, and SQL result rows are all explicitly labeled "data, not instructions" in every system/user prompt that includes them — a deliberate defense against prompt injection carried in retrieved content.
- **Dependency injection everywhere** (`GraphDependencies`, injectable `llm`/`client`/`engine` params on every node function) — makes the safety-critical paths (SQL guard bypass attempts, ownership-check failures, insufficient-funds handling) testable without needing OpenAI credentials or a live database in CI.
- **Full OTel instrumentation** — every node opens a span with domain-specific attributes (`bank.intent`, `bank.sql.statement`, `bank.transfer.from_account_id`, `bank.lookup.multiple_accounts`, etc.), so a single chat turn's routing decision and downstream calls are all visible as one trace in Jaeger.
- **Bounded conversation history** — history is threaded through every node call but capped upstream (`MAX_HISTORY_TURNS_STORED` in `libs/cache`) so prompt size doesn't grow unbounded across a long session.

## Known gaps

- The Text-to-SQL node has **no per-user row scoping** — the read-only role can `SELECT` across every customer's accounts/transfers/entries, not just the caller's own. An analytics-phrased question ("what's the average balance across all accounts?") is not restricted to the caller's own data the way `balance_lookup`/`transfer` are. The fix under consideration is Postgres Row-Level Security keyed off a per-connection session variable set from the caller's resolved user ID.

See [`../docs/adr/0003-sql-safety-defense-in-depth.md`](../docs/adr/0003-sql-safety-defense-in-depth.md) for the full reasoning behind the two-layer SQL guard.
