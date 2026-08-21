# ADR 0007: Defense-in-depth security model

## Status
Accepted

## Context
A banking assistant driven by an LLM has a wider attack surface than a typical CRUD API: prompt injection via retrieved documents/search results, LLM-generated SQL that could in principle contain a write statement, and the usual application-security concerns (auth, rate limiting, secrets in telemetry). A single control per risk is fragile — any one bypass becomes a full compromise.

## Decision
Layer independent controls per risk, so a single failure degrades rather than compromises:

| Risk | Layer 1 | Layer 2 |
|---|---|---|
| LLM-generated write SQL | Regex blocklist (`sql_guard.py`) | Read-only Postgres role (ADR 0003) |
| Prompt injection via RAG/web content | Untrusted-data prompt framing | Adversarial eval suite, zero-tolerance (`test_prompt_injection_eval.py`) |
| Dropped Temporal→sidecar progress event | Redis Streams consumer groups (ADR 0005) | Fallback poll of Temporal's workflow result |
| Financial data in traces | Manual span attributes only where needed | `RedactingSpanExporter` scrubs account-ID/balance-shaped keys before export |
| Unauthenticated backend access | Bearer-token auth (`require_api_key`) on write endpoints | Rate limiting (`enforce_rate_limit`, Redis-backed, 429 past threshold) |

## Consequences
- More code per risk than a single control would need — each layer is small, but there are two of them.
- Real, adversarial tests exist for the layers that matter most (`ai_engine/tests/test_defense_in_depth.py`, `ai_engine/evals/test_prompt_injection_eval.py`, `ai_engine/evals/test_safety_eval.py`), not just unit tests of the happy path.
- Scope boundary, documented rather than silently skipped: `GET /accounts/{id}` stays unauthenticated because the frontend dashboard fetches it directly from the browser, where a shared secret can't safely live — see `docs/SECURITY.md` for the full threat model and this tradeoff.
