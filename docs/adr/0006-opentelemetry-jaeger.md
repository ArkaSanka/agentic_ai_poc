# ADR 0006: OpenTelemetry + Jaeger for tracing, not LangSmith

## Status
Accepted

## Context
LangGraph applications commonly use LangSmith for tracing, since it understands LangChain/LangGraph constructs natively. This system, however, spans more than the LangGraph engine: a Node.js CopilotKit sidecar, a Temporal workflow/activity boundary, a FastAPI backend, and Postgres queries — none of which LangSmith instruments out of the box.

## Decision
Use vendor-neutral OpenTelemetry, self-hosted Jaeger as the trace sink. `libs/observability/otel_setup.py` provides one shared bootstrap (`TracerProvider`, OTLP exporter, resource attributes) used by every Python service; `copilotkit_runtime/instrumentation.ts` does the equivalent for Node via `@opentelemetry/sdk-node`. Manual spans in `ai_engine/graph.py` cover LangGraph-specific detail (router decision, retry counts, safety-interceptor events) that generic HTTP/SQL auto-instrumentation wouldn't capture. Temporal's own `TracingInterceptor` carries trace context across the workflow/activity boundary.

## Consequences
- One tracing story across the whole polyglot system (Python + Node, HTTP + Temporal + Postgres), instead of LangSmith for the LangGraph piece and something else for everything around it.
- More setup than LangSmith's near-zero-config LangChain integration — auto-instrumentation had to be wired per-service (`instrument_fastapi`, `instrument_httpx`, `instrument_sqlalchemy`), and LangGraph-specific spans had to be added by hand.
- Self-hosted means no vendor dependency or per-seat cost, at the cost of operating Jaeger ourselves (a single `jaegertracing/all-in-one` container for this scale, per `docs/RUNBOOK.md`).
