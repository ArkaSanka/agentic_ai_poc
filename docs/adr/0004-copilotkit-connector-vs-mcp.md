# ADR 0004: CopilotKit connects via Temporal + AG-UI agent, not MCP

## Status
Accepted

## Context
The PRD's architecture routed both Slack and the CopilotKit frontend through the same MCP server. In practice, CopilotKit's own protocol (AG-UI, via `@ag-ui/client`'s `AbstractAgent`) and MCP serve different purposes: MCP is a tool-exposure protocol for external clients (Slack, Claude Desktop); CopilotKit's runtime expects an agent that speaks its own event stream (`RUN_STARTED`, `TEXT_MESSAGE_*`, `RUN_FINISHED`).

Separately, mid-build the requirement changed from "CopilotKit calls a synchronous FastAPI connector" to "CopilotKit's agent execution should be horizontally scalable and durable" — which motivated adding Temporal as the actual execution layer for this path (see the Temporal-vs-Celery discussion below).

## Decision
- MCP (`mcp_server/`) is scoped to Slack and external MCP clients only.
- CopilotKit's frontend talks to `copilotkit_runtime/` (Node.js), which implements `AbstractAgent` and bridges to a self-hosted Temporal workflow (`temporal_worker/`) running the same compiled LangGraph graph as an Activity.
- Considered and rejected: Celery instead of Temporal. Celery would reuse the already-planned Redis as a broker (less new infra), but lacks Temporal's workflow replay/durability guarantees — a materially weaker "durable execution" story for the same complexity budget. Temporal is fully open source and self-hostable (Apache-2.0, no Temporal Cloud dependency), so the OSS constraint wasn't a blocker.
- Considered and rejected: LangGraph Platform as the execution layer. It's the more turnkey option for scaling a LangGraph graph specifically, but Temporal was chosen deliberately as a stronger distributed-systems portfolio signal.

## Consequences
- Two thin wrappers around one graph (`mcp_server/server.py` and `temporal_worker/activities.py`) instead of one — both stay small because all real logic lives in `ai_engine`.
- The CopilotKit path gains real infrastructure: a Temporal server + worker, and a Redis Streams bridge for progress — a non-trivial addition to the single-EC2 deployment's resource footprint (see `docs/RUNBOOK.md` sizing guidance).
- A chat turn now involves cross-process, cross-language coordination (Node sidecar, Python worker, Temporal server) instead of one synchronous HTTP call — genuinely more moving parts, traded for retries, replay, and visibility into every execution via the Temporal UI.
