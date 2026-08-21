# Architecture

## Overview

SimpleBank AI is a multi-agent banking assistant with two independent entry points — a CopilotKit chat frontend and a Slack bot — that converge on one LangGraph-routed engine, which in turn dispatches to four possible backends: a document store (RAG), the banking database (Text-to-SQL analytics), the banking API itself (transactions), and the open web (Exa search).

See the diagram and service table in [`README.md`](../README.md#architecture).

## Why two connectors, not one

The PRD's original design routed both Slack and the frontend through a single MCP server. This build splits them:

- **Slack → MCP Server (FastMCP)**: direct, in-process graph execution. Slack's request/reply model doesn't benefit from durable-workflow treatment at expected volume, and MCP is genuinely the right protocol for exposing `query_bank_intelligence` to Slack and other MCP clients (e.g. Claude Desktop).
- **CopilotKit frontend → Agent Runtime**: routed through a self-hosted Temporal workflow instead. The Node.js `copilotkit_runtime` sidecar implements CopilotKit's `AbstractAgent` (AG-UI protocol) and uses `signalWithStart` to deliver each chat turn to one long-lived `BankIntelligenceWorkflow` per thread — starting it on the first turn, signaling the same running execution on every turn after, and letting it idle-timeout when the session goes quiet; a Python `temporal_worker` runs the compiled LangGraph graph as an Activity per turn, streaming progress to a Redis Stream that the sidecar reads via a consumer group and re-emits as AG-UI text events.

This is an intentional asymmetry: the CopilotKit path is the higher-traffic, user-facing surface where durable execution (retries, replay, visibility) and horizontal worker scaling earn their complexity; the Slack path doesn't need it yet. See [`docs/adr/0004-copilotkit-connector-vs-mcp.md`](adr/0004-copilotkit-connector-vs-mcp.md).

## Why not the CopilotKit `CopilotServiceAdapter`

An earlier iteration of `copilotkit_runtime` implemented the older `CopilotServiceAdapter` interface. The installed CopilotKit runtime version auto-wraps any adapter without explicit `agents` config into a `BuiltInAgent`, which requires a real, directly-callable LLM (`provider`/`model` strings resolved through the Vercel AI SDK) — and crashed on the first real request with `Service adapter "unknown" does not provide model information`. The actual correct extension point for a non-LLM backend (ours bridges to Temporal, not a language model CopilotKit can call directly) is `AbstractAgent` from `@ag-ui/client`, registered via `agents: { default: new TemporalAgent() }`. See `copilotkit_runtime/temporalAgent.ts`.

## The LangGraph engine

`ai_engine/graph.py` compiles a 4-way `StateGraph`:

1. **Router** — `gpt-4o-mini` with Pydantic structured output classifies the message into `rag_documents`, `text_to_sql`, `simplebank_service`, or `web_search`.
2. **RAG node** — Qdrant similarity search over embedded policy docs, strictly grounded: the synthesis prompt is constrained to retrieved context only, and explicitly declines ("not covered in our policy documents") rather than guessing when retrieval is empty. This is what keeps `rag_documents` and `web_search` cleanly separated as distinct intents rather than RAG silently absorbing web search's job.
3. **Text-to-SQL node** — generates a `SELECT` statement, dry-runs it via `EXPLAIN`, self-corrects on syntax error (max 3 attempts), then executes over a **read-only** Postgres connection (see Security below).
4. **Banking node** — extracts transfer parameters via structured output, calls the FastAPI backend over HTTP.
5. **Web-search node** — Exa search+contents, same untrusted-data prompt framing as RAG.

Every node is wrapped in an injectable `GraphDependencies` dataclass so the whole graph is testable with fakes — no test in this repo needs a live LLM to verify routing, error handling, or wiring correctness (see `ai_engine/tests/test_graph.py`).

## Data flow: a CopilotKit chat turn

```
Browser → Next.js → copilotkit_runtime (Node) → Temporal.signalWithStart(BankIntelligenceWorkflow, thread-scoped ID)
                                                        ↓ (submit_message signal, one per turn)
                                          temporal_worker (Python) runs ai_engine.graph as an Activity
                                                        ↓ (per LangGraph node)
                                          Redis XADD run-progress:<runId>
                                                        ↓
                              copilotkit_runtime XREADGROUP ← Redis
                                                        ↓
                                          AG-UI TEXT_MESSAGE_* events → browser
```

The workflow is keyed by `thread_id`, not `runId` — one execution spans the whole chat session, and `signalWithStart` either starts it (first turn) or signals the already-running one (every turn after). If the Redis Stream never delivers a terminal event for a turn (a dropped entry, a sidecar hiccup), the sidecar falls back to polling the workflow's `get_result` query for that `runId` — `handle.result()` no longer works as a backstop here, since the workflow doesn't complete until the session idle-times-out, not after a single turn.

## Data flow: a Slack message

Slack is a chat-driven surface, not a stateless callback: a thread carries conversation memory, and the bot's reply message is edited in place as the graph makes progress rather than appearing all at once. See [`docs/adr/0008-slack-conversational-memory-and-streaming.md`](adr/0008-slack-conversational-memory-and-streaming.md).

```
Slack message → mcp_server /slack/events (signature-verified)
             → load history from Redis (key: {channel}:{thread_ts or ts})
             → chat.postMessage("Working on it…")            [placeholder]
             → ai_engine.graph.stream(..., history=...)
                   ↓ router node output (intent)
             → chat.update(intent-specific progress message)  [e.g. "Running the numbers…"]
                   ↓ terminal node output (response, updated history)
             → chat.update(final answer)                      [same message, in place]
             → save updated history to Redis
             → (if simplebank_service transfer succeeded) Slack webhook alert
```

A reply within an existing Slack thread reuses that thread's memory; a fresh top-level message starts a new one. History is capped to the most recent 20 turns in storage (1-hour inactivity TTL) and the most recent 6 turns are actually injected into any single LLM prompt.

## Observability

Every Python service (`backend`, `mcp_server`, `temporal_worker`) and the Node sidecar export OpenTelemetry traces via OTLP to Jaeger, using a shared bootstrap in `libs/observability/otel_setup.py`. Temporal's own `TracingInterceptor` carries trace context across the workflow/activity boundary, so a single Jaeger trace spans sidecar → Temporal → LangGraph node → backend/Postgres for one chat turn. A `RedactingSpanExporter` scrubs account-ID/balance-shaped attribute values before they leave the process (see [`docs/SECURITY.md`](SECURITY.md)).

## Deployment topology

Single EC2 host, 11 containers via Docker Compose: `postgres`, `qdrant`, `redis`, `temporal` (+`temporal-ui`), `jaeger`, `backend`, `mcp_server`, `temporal_worker`, `copilotkit_runtime`, `frontend`. nginx fronts only `frontend`, `backend`, and `mcp_server`'s `/slack/` path; Postgres/Qdrant/Redis/Temporal/Jaeger's OTLP ports stay on the internal Compose network. See [`docs/RUNBOOK.md`](RUNBOOK.md).
