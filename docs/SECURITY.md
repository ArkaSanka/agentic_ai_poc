# Security

This is a portfolio project, not a production banking system — this document is explicit about both what's genuinely defended and where the scope deliberately stops, rather than implying more coverage than exists.

## Threat model

| Threat | Defense | Verified by |
|---|---|---|
| LLM-generated SQL contains a write statement | Regex blocklist + read-only Postgres role (two independent layers, ADR 0003) | `ai_engine/tests/test_defense_in_depth.py` — proves the DB layer rejects a write even with the regex simulated-bypassed |
| Prompt injection via retrieved documents/search results | Untrusted-data prompt framing in RAG/web-search nodes; zero-tolerance adversarial eval | `ai_engine/evals/test_prompt_injection_eval.py` |
| Conversation history growing prompts unboundedly / stale context leaking across users | Redis-backed history capped to 20 stored turns / 6 injected per prompt, 1-hour inactivity TTL, keyed per Slack thread or MCP `thread_id` — never shared across keys | `libs/cache/tests/test_conversation_history.py` |
| Unauthenticated writes to the banking API | Bearer-token auth on `POST /users`, `POST /transfers` | `backend/tests/test_auth.py` |
| Abuse / cost blowout via repeated requests | Redis-backed rate limiting (429 past threshold) on `POST /transfers` | `backend/tests/test_rate_limit.py` |
| Account numbers/balances leaking into traces | `RedactingSpanExporter` scrubs matching attribute keys before OTLP export | `libs/observability/tests/test_redaction.py`, manually confirmed in a live Jaeger UI |
| Forged Slack events | HMAC signature verification with timestamp replay-window on `/slack/events` | `mcp_server/tests/test_signature_verification.py` |
| XSS via LLM-generated chat content | CopilotKit's `<CopilotSidebar>` renders responses as sanitized Markdown by default (no raw HTML injection) | Library default, not custom code — no additional action taken |
| Containers running as root | Every Dockerfile creates and switches to a non-root `appuser` | `*/Dockerfile` |

## Known scope limitations (deliberate, not oversights)

- **`GET /accounts/{id}` is unauthenticated.** The Phase 6 frontend dashboard fetches it directly from the browser; a shared secret can't safely live client-side, and this repo doesn't implement a session/cookie-based auth system. A real multi-tenant product would need one before shipping this dashboard pattern.
- **`BACKEND_API_KEY` is a single shared secret, not per-client credentials.** Adequate for this single-tenant portfolio scope; a real deployment serving multiple clients should use OAuth2/JWT with per-client identity (see ADR 0007).
- **The Temporal client (`copilotkit_runtime`) doesn't use mTLS/namespace-scoped credentials.** The self-hosted Temporal server here has no auth configured at all — acceptable because it's not exposed outside the Docker Compose internal network. A production Temporal deployment (or Temporal Cloud) would need this.
- **Redis Streams have no per-stream ACLs.** Any process with `REDIS_URL` can read/write any run's progress stream. Mitigated by Redis never being exposed outside the internal Compose network — not by application-level access control.
- **Conversation history (`conversation:<thread_key>`) is stored in Redis as plaintext JSON, unencrypted at rest.** Same mitigation as above — Redis stays internal to the Compose network — not a substitute for encryption in a real multi-tenant deployment. It's the same trust boundary as the progress streams, not a new one; adding history to a node's prompt is not a new prompt-injection surface (see ADR 0008) since it's the requesting user's own prior turns, framed as ordinary conversation messages, not external/untrusted "reference material."
- **No WAF, no DDoS protection, no secrets manager.** Secrets live in a `.env` file (gitignored) and Docker Compose environment variables. A real production deployment should use a proper secrets manager (AWS Secrets Manager, Vault) instead.

## Reporting

This is a portfolio project with no production users or real financial data. If you find something interesting anyway, open an issue.
