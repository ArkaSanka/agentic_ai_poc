# temporal_worker

Runs the `ai_engine` LangGraph agent as a Temporal Activity for the CopilotKit chat path — the durable-execution counterpart to `mcp_server`'s direct in-process path.

## Business logic / design

- **One long-lived `BankIntelligenceWorkflow` per chat *session* (`thread_id`), not per turn.** Each user message arrives as a `submit_message` signal rather than starting a new workflow — `copilotkit_runtime` uses `signalWithStart` so the first turn starts the workflow and every turn after signals the same running execution. A single Temporal-visible history spans the whole conversation.
- **Per-turn results via query, not workflow return.** Since the workflow doesn't complete after one turn, a turn's result is stored in workflow state and retrieved with the `get_result` query — the caller polls this instead of awaiting `handle.result()`.
- **`run_bank_assistant_graph`** (the Activity) streams the graph's node-by-node progress to Redis as it runs (`publish_progress`), then returns the final state, which the workflow stores for that turn's `run_id`.

## Resiliency

- **Per-turn retry, session-level fault isolation.** Each turn's activity has `RetryPolicy(maximum_attempts=3)`. If a turn still fails after retries, the workflow catches it, records an error result for that turn, and **keeps running** — one bad message (a transient LLM/API failure) doesn't force the customer to restart the whole conversation.
- **Idle timeout.** A session with no new turns for 30 minutes exits cleanly (`workflow.wait_condition(..., timeout=SESSION_IDLE_TIMEOUT)`). The next message's `signalWithStart` transparently begins a fresh workflow execution under the same ID — no special client-side handling needed.
- **Bounded history via `continue_as_new`.** After 200 turns, the workflow restarts its own execution to keep Temporal's replay history from growing unbounded. This is safe because conversation history itself lives in Redis (`libs/cache`), not workflow memory — nothing needs to be carried forward across the restart.
- **Distributed tracing across the durable-execution boundary.** `TracingInterceptor` continues the OTel trace context that `copilotkit_runtime` injects into the workflow-start headers, so a single chat turn's trace spans HTTP → Temporal → Activity → LangGraph as one connected trace in Jaeger, not three disconnected ones.

## Optimizations

- `ThreadPoolExecutor(max_workers=10)` sets the worker's per-process activity concurrency. Since activities are I/O-bound (LLM calls, HTTP calls to `backend`/Qdrant), this is the first knob to tune before adding more worker replicas when scaling — raising it is cheaper than spinning up additional containers, up to the point where a single process's memory/network becomes the bottleneck.
