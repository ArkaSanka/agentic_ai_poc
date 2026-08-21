# SimpleBank AI

A Python multi-agent banking assistant, built from scratch as a portfolio project: a FastAPI core banking engine with real ACID transfer guarantees, a LangGraph-routed AI assistant (document RAG, Text-to-SQL analytics, live banking transactions, web search), a Slack integration via MCP, and a Temporal-backed execution layer behind a CopilotKit/Next.js chat frontend — instrumented end-to-end with OpenTelemetry, gated by automated evals, and hardened with defense-in-depth security.

## Architecture

```mermaid
flowchart TB
    subgraph clients["Clients"]
        NextJS["Next.js + CopilotKit<br/>Sidebar chat UI"]
        Slack["Slack"]
    end

    subgraph connectors["Connectors"]
        Sidecar["CopilotKit Runtime<br/>Node.js sidecar"]
        MCP["MCP Server<br/>FastMCP · SSE"]
    end

    subgraph execution["Execution"]
        Temporal["Temporal<br/>server + worker · self-hosted"]
    end

    Redis[("Redis<br/>Streams · cache · limits")]

    Engine["LangGraph Router<br/>RAG / SQL / Banking / Web"]

    subgraph backends["Backends"]
        Qdrant[("Qdrant<br/>RAG vector store")]
        Postgres[("Postgres<br/>banking + Temporal state")]
        Backend["FastAPI Backend<br/>users · accounts · transfers"]
        Exa["Exa Web Search"]
    end

    Jaeger["OpenTelemetry → Jaeger<br/>(every service)"]

    NextJS -->|chat message| Sidecar
    Slack -->|webhook event| MCP
    Sidecar -->|XREADGROUP| Redis
    Sidecar -->|start workflow| Temporal
    Temporal -->|XADD progress| Redis
    Temporal -->|runs as Activity| Engine
    MCP -->|invokes graph| Engine
    MCP -->|history load/save| Redis
    Engine --> Qdrant
    Engine --> Postgres
    Engine --> Backend
    Engine --> Exa

    style Jaeger fill:none,stroke-dasharray: 4 3
```

The CopilotKit chat path (left) adds a Temporal workflow hop for durable, horizontally-scalable execution; the Slack path (right) calls the same LangGraph router directly, in-process, streaming per-node progress into an editable Slack message and carrying conversation memory per thread via Redis — a deliberate asymmetry in *how* each path executes, not an oversight, and not a difference in how conversational either feels (see [`docs/adr/`](docs/adr/)). Both converge on one router and one set of backends, and every hop is traced into Jaeger.

## Services

Each module has its own README covering its business logic, optimizations, and resiliency/fault-handling in more depth than fits here.

| Service | Language | Purpose |
|---|---|---|
| [`backend/`](backend/README.md) | Python / FastAPI | Core banking: users, accounts, transfers with row-locked ACID transfers |
| [`ai_engine/`](ai_engine/README.md) | Python / LangGraph | Intent router + RAG, Text-to-SQL, banking, web-search nodes (a library, not a standalone service) |
| [`mcp_server/`](mcp_server/README.md) | Python / FastMCP | Slack integration (inbound Events API with streamed progress + per-thread memory, outbound transfer alerts), exposes `query_bank_intelligence` |
| [`temporal_worker/`](temporal_worker/README.md) | Python / Temporal | Runs the LangGraph agent as a Temporal Activity for the CopilotKit path — one long-lived workflow per chat session |
| [`copilotkit_runtime/`](copilotkit_runtime/README.md) | Node.js / TypeScript | CopilotKit's AG-UI agent, bridges to Temporal + Redis Streams |
| [`frontend/`](frontend/README.md) | Next.js / React | Login-gated chat dashboard with the CopilotKit sidebar |
| [`libs/observability/`](libs/observability/README.md) | Python | Shared OpenTelemetry bootstrap + redaction, used by every Python service |
| [`libs/cache/`](libs/cache/README.md) | Python | Shared Redis client (streams, sessions, rate limiting, conversation history) |
| [`infra/`](infra/README.md) | Docker Compose / nginx | Deployment: 11-container stack, single-host reverse proxy, EC2 bootstrap script |

## Flows

- **Web chat (CopilotKit)**: browser → `frontend` (authenticated, session token forwarded) → `copilotkit_runtime` (`signalWithStart`, one long-lived Temporal workflow per session) → `temporal_worker` runs `ai_engine.graph` as an Activity → progress streamed to the browser via Redis Streams. See `copilotkit_runtime/README.md` and `temporal_worker/README.md`.
- **Slack**: Slack Events API → `mcp_server` (HMAC-verified, deduplicated) → `ai_engine.graph` run directly in-process → progress reflected via live-edited Slack messages, conversation memory per Slack thread in Redis. See `mcp_server/README.md`.
- **Both paths converge** on the same `ai_engine` router, which dispatches to RAG (Qdrant), Text-to-SQL (read-only Postgres), live banking actions (`backend`), or web search (Exa) — see `ai_engine/README.md` for the routing logic itself.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full data-flow diagrams of each path.

## Prerequisites

- **Docker + Docker Compose plugin** — the entire stack (11 containers) runs via `docker compose`; no local Python/Node toolchain is required just to run it.
- **An OpenAI API key** (`OPENAI_API_KEY`) — required. Every LLM-calling node (router, RAG, Text-to-SQL, banking parameter extraction) uses it; the stack won't produce useful answers without one.
- **Optional, feature-gated:**
  - `EXA_API_KEY` — only needed for the `web_search` intent; other intents work without it.
  - `SLACK_SIGNING_SECRET` / `SLACK_BOT_TOKEN` / `SLACK_WEBHOOK_URL` — only needed to actually wire up the Slack integration (`mcp_server`); the rest of the stack runs fine without Slack configured.
  - `BACKEND_API_KEY` — technically optional to start the stack, but required for `backend`'s per-user account-ownership checks to actually be enforced on the trusted-service auth path (Slack/MCP callers). Generate a long random value and set it — see `backend/README.md`.
- For local (non-Docker) development of an individual Python service — running its tests directly, iterating without a rebuild — that service's own `pyproject.toml` and a `python3 -m venv` are enough; see [Development](#development) below.

## Quickstart (local, Docker Compose)

```bash
cp .env.example .env   # fill in OPENAI_API_KEY and BACKEND_API_KEY at minimum
cd infra
docker compose --env-file ../.env up -d --build
docker compose run --rm ingest   # embeds data/policy_docs/*.md into Qdrant
```

- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- Jaeger UI: http://localhost:16686
- Temporal UI: http://localhost:8080

See [`docs/RUNBOOK.md`](docs/RUNBOOK.md) for EC2 deployment and operational details.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — component responsibilities, data flow, key design decisions
- [`docs/adr/`](docs/adr/) — architecture decision records
- [`docs/API.md`](docs/API.md) — backend REST API reference
- [`docs/RUNBOOK.md`](docs/RUNBOOK.md) — deploy, rollback, secrets rotation, reading a trace
- [`docs/TESTING.md`](docs/TESTING.md) — acceptance testing protocol
- [`docs/EVALS.md`](docs/EVALS.md) — AI component eval results (generated by `ai_engine/evals/report.py`)
- [`docs/SECURITY.md`](docs/SECURITY.md) — threat model and defense-in-depth measures

## Development

Each Python service has its own virtualenv and `pyproject.toml`. Cross-service imports (`ai_engine`, `libs/observability`, `libs/cache`) resolve via `PYTHONPATH`, not pip installs — see any service's Dockerfile for the exact `ENV PYTHONPATH=...` used in production. For local dev:

```bash
export PYTHONPATH="$(pwd):$(pwd)/libs"
cd <service> && python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
python -m pytest tests/
```

`ai_engine/evals/` additionally requires `OPENAI_API_KEY` for the router, RAG, Text-to-SQL, and prompt-injection suites — the safety eval runs without one.
