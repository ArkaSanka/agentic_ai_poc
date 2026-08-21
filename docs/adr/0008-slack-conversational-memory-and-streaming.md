# ADR 0008: Slack conversational memory and incremental progress via chat.update

## Status
Accepted

## Context
The original Slack integration (see ADR 0004) was a stateless one-shot callback: `mcp_server` invoked the LangGraph graph once per message and posted a single `chat.postMessage` reply. Two things fell short of feeling like a real chat product:

1. **No memory.** Each message was independent — a follow-up like "and for personal loans?" had no idea what "loan threshold" referred to. `query_bank_intelligence`'s docstring already claimed `thread_id` "scopes multi-turn memory," but nothing backed that claim; it was passed into the graph state and never used.
2. **No incremental feedback.** A user waited in silence for the full LangGraph run (routing + retrieval/SQL/transfer/search + LLM synthesis) before seeing anything, unlike the CopilotKit frontend, which streams `TEXT_MESSAGE_*` AG-UI events as the graph progresses (see ADR 0004, ADR 0005).

## Decision

**Memory** — a custom Redis-backed store, not a LangGraph checkpointer library:
- `libs/cache/redis_client.py` gains `load_conversation_history`/`save_conversation_history`, storing `[{"role": "user"|"assistant", "content": str}, ...]` as a JSON blob under `conversation:<thread_key>`, capped to the most recent 20 turns, with a 1-hour inactivity TTL.
- `ai_engine/graph.py`'s `BankAssistantState` gains a `history: Annotated[list[dict], operator.add]` field. Each terminal node (RAG/SQL/banking/web-search) appends `{user turn, assistant turn}` on return; LangGraph's `operator.add` reducer concatenates rather than overwrites, so a caller re-invoking the graph with the previous turn's `history` gets a strictly growing transcript.
- `ai_engine/history.py`'s `history_to_messages()` renders the most recent 6 stored turns as LangChain messages, prepended to each node's system+question prompt (router, RAG, SQL, banking-param-extraction, web-search all accept an optional `history` kwarg).
- Both `mcp_server`'s `query_bank_intelligence` MCP tool and the Slack inbound handler load history before invoking the graph and save the graph's returned `history` after.
- Slack's memory key is `{channel}:{thread_ts or ts}` — replies within an existing Slack thread share one conversation; a fresh top-level message starts a new one. This mirrors how a human would read Slack threading, without requiring a separate thread-ID scheme.

Rejected: a third-party LangGraph checkpointer (e.g. `langgraph-checkpoint-redis`). It would add an unverified dependency this late in the build for behavior (list of turns, capped, TTL'd) that's a few lines of code on infrastructure (Redis, JSON) already built, tested, and proven elsewhere in this repo (`run-progress` streams, rate limiting).

**Incremental feedback** — `graph.stream(state, stream_mode="updates")` instead of `graph.invoke()`, the same pattern `temporal_worker/activities.py` already uses to bridge LangGraph progress to the CopilotKit frontend:
- The Slack handler posts a placeholder (`:hourglass_flowing_sand: Working on it…`) via `chat.postMessage` immediately, capturing its `ts`.
- As the graph streams node updates, the `router` node's output (the classified intent) triggers one `chat.update` with an intent-specific message (e.g. `:bar_chart: Running the numbers…` for `text_to_sql`).
- The terminal node's output triggers a final `chat.update` with the real answer, replacing the placeholder in place — so the same Slack message transitions from placeholder → progress → answer, rather than three separate messages cluttering the thread.

## Consequences
- Slack now behaves like a genuine chat surface — memory carries across a thread, and the user sees the bot "thinking" instead of a long silent gap — closer to parity with the CopilotKit sidebar's streaming experience.
- `mcp_server/slack/inbound.py`'s handler function grew from a single `graph.invoke()` call to owning the placeholder-post/stream/update lifecycle; `register_slack_routes()` gained an optional `redis_client` param (defaults to `build_redis_client()`) so tests can inject a fake, matching the existing `slack_client` injection pattern.
- Chat history is now included in LLM prompts. This is **not** a new prompt-injection surface (see `docs/SECURITY.md`): it's the same user's own prior turns, not external/untrusted content, and is added as ordinary conversation messages rather than framed as retrieved "reference material."
- `mcp_server/tests/test_server.py` and `mcp_server/tests/test_inbound.py` were rewritten to fake Redis (`_FakeRedis`, a minimal `.get`/`.set` double) and, for Slack, a graph that yields streamed `{node: output}` updates instead of a single return value.
- The FastMCP tool path (`query_bank_intelligence`) reuses the same history load/save helpers as Slack, so a Claude Desktop or other MCP client calling the tool with a stable `thread_id` also gets multi-turn memory — this was the docstring's original promise, now actually true.
