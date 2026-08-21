# Testing & Acceptance Protocol

## Running each service's test suite

Every Python service needs `PYTHONPATH` set to the repo root (+ `libs/`) for the flat cross-service imports to resolve locally (see `README.md#development`):

```bash
export PYTHONPATH="$(pwd):$(pwd)/libs"
```

| Service | Command | Needs |
|---|---|---|
| `backend/` | `pytest tests/` | Postgres (`DATABASE_URL`, `TEST_DATABASE_URL`) |
| `ai_engine/` | `pytest tests/` | Postgres, Qdrant, running `backend` |
| `ai_engine/` | `pytest evals/` | Above + `OPENAI_API_KEY` for router/RAG/SQL/prompt-injection suites (safety suite runs without one) |
| `mcp_server/` | `pytest tests/` | None — fully mocked/faked |
| `temporal_worker/` | `pytest tests/` | Real Temporal dev server (`temporal server start-dev`) + Redis |
| `copilotkit_runtime/` | `npm test` | Real Temporal dev server + Redis (spawns a fake Python worker as a test fixture) |
| `frontend/` | `npm run build` | None (build-time type/compile check) |
| `libs/observability/` | `pytest tests/` (via any Python service's venv) | None |

## The PRD's three acceptance paths

These exercise the actual routing + node logic end-to-end, through the real CopilotKit sidebar and Slack, not just unit tests.

### 1. RAG path
**Prompt**: "What is our maximum corporate loan threshold policy?"
**Expected**: routes to `rag_documents`, cites `loan_policy.md`, answer contains "$2,000,000".
**Precondition**: `docker compose run --rm ingest` has been run at least once.

### 2. Analytics SQL path
**Prompt**: "What is the sum total balance across all active USD user records?"
**Expected**: routes to `text_to_sql`, executes a guarded `SELECT SUM(...)`, returns a conversational answer — never a raw SQL dump.

### 3. Core service path
**Prompt**: "Execute a transfer of $25 from account ID 10 to account ID 11"
**Expected**: routes to `simplebank_service`, the transfer commits atomically (verify via `GET /accounts/10` and `GET /accounts/11` before/after), and a Slack alert fires if `SLACK_WEBHOOK_URL` is configured.
**Precondition**: accounts 10 and 11 exist with USD balances — seed them via `POST /users` calls if starting from an empty database (there is no dedicated seed script; account IDs are assigned sequentially by Postgres, so the 10th and 11th created accounts get IDs 10/11 on a fresh database).

## What's covered by automated tests vs. manual verification

**Automated and passing without any external API key**: backend ACID/concurrency, all node wiring and error handling (via dependency-injected fakes), MCP Slack signature verification and event handling (including the placeholder-post → streamed progress `chat.update` → final-answer `chat.update` sequence, and Redis-backed conversation-history load/save, all against faked Redis/Slack clients — see `mcp_server/tests/test_inbound.py`), Temporal workflow/activity execution and Redis Streams delivery (including a restart-mid-workflow scenario), the safety eval (100% adversarial-SQL block rate), read-only-role defense in depth, backend auth and rate limiting, OTel span redaction.

**Requires `OPENAI_API_KEY` to actually measure quality, not just wiring**: router classification accuracy, RAG answer faithfulness/grounding, Text-to-SQL correctness against a reference query, prompt-injection resistance. These suites are structured to skip cleanly with a clear reason when the key is absent (see `docs/EVALS.md`) rather than report a fake pass.

**Requires a real Exa API key**: the web-search node's actual search behavior (its wiring, prompt framing, and fallback-on-no-results are covered by fakes without one).

**Manual (not automated in this repo)**: visually confirming the CopilotKit sidebar UI in a real browser, an actual Slack workspace round-trip (requires a registered Slack app + public HTTPS endpoint), and a full EC2 deploy dry-run.
