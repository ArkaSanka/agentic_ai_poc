# copilotkit_runtime

Node.js sidecar bridging CopilotKit's AG-UI agent protocol to the Temporal workflow layer. Implements `AbstractAgent` from `@ag-ui/client` directly, registered via `agents: { default: new TemporalAgent() }` — not CopilotKit's `CopilotServiceAdapter`, which expects a directly-callable LLM and doesn't fit a backend that bridges to Temporal instead (see [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md#why-not-the-copilotkit-copilotserviceadapter)).

## Business logic

- **`signalWithStart`**, not `workflow.start`. The first turn on a thread starts `BankIntelligenceWorkflow`; every turn after signals the same still-running execution atomically. If a prior session already idle-timed-out, the same call transparently starts a fresh one under the same workflow ID.
- **Per-user thread scoping.** The client-supplied `threadId` is namespaced by a SHA-256 hash of the caller's session token before being used as the Temporal workflow ID and Redis conversation-history key: `scope:threadId`, where `scope` is `anon` for an unauthenticated caller. This is what guarantees two different logged-in users can never land on the same session workflow or read each other's conversation history — even if their client-generated `threadId` values happen to collide. The token itself is hashed rather than used raw so it never appears in a Temporal workflow ID or Redis key (both visible via the Temporal UI / `redis-cli`).
- **Session token propagation.** `RunAgentInput.forwardedProps.sessionToken` — populated by the frontend's `CopilotKit` provider via its `properties` prop — is forwarded into the `submit_message` signal, reaching `ai_engine`'s banking nodes so backend calls authenticate as the actual logged-in user instead of falling back to the trusted-service path.

## Resiliency

- **Redis Streams with a consumer group**, not Pub/Sub, for reading per-turn progress (`run-progress:<runId>`). A sidecar reconnect resumes from where it left off via `XREADGROUP`/`XACK` — nothing published while disconnected is lost, unlike Pub/Sub where a disconnected subscriber simply misses messages.
- **Two independent completion signals.** The primary path watches the Redis stream for a `__complete__` marker; if that never arrives (a dropped entry, a sidecar hiccup), a bounded poll of the workflow's `get_result` query acts as a backstop. `handle.result()` can't serve as a backstop here — the workflow now outlives a single turn, so it won't resolve until the whole session idle-times-out, unlike the earlier one-workflow-per-turn design.
- **OTel context propagation into Temporal.** `OpenTelemetryWorkflowClientInterceptor` injects the active span context into the workflow-start headers, so `temporal_worker`'s `TracingInterceptor` continues this request's trace across the client→workflow boundary instead of starting a disconnected one.
