# mcp_server

FastMCP server: the Slack integration, plus a generic `query_bank_intelligence` MCP tool exposed to any MCP client (Slack, Claude Desktop, etc.). Runs the `ai_engine` graph **directly in-process** — deliberately not routed through Temporal, unlike the CopilotKit path (see [`../docs/adr/0004-copilotkit-connector-vs-mcp.md`](../docs/adr/0004-copilotkit-connector-vs-mcp.md)).

## Business logic

- **`query_bank_intelligence(message, thread_id)`** — the MCP tool itself. Loads conversation history for `thread_id` from Redis before routing, saves the updated history back after, and fires a transfer alert if the turn completed a transfer.
- **Slack inbound** (`slack/inbound.py`): posts a placeholder "Working on it…" message immediately on receiving an event, then edits that same message in place (`chat.update`) as the router's intent becomes known — a different progress message per intent (`:books: Checking our policy documents…`, `:bar_chart: Running the numbers…`, etc.) — and finally replaces it with the real answer. A Slack thread reads as a live, updating conversation rather than one message that appears after a long delay.
- **Thread continuity**: `thread_key = f"{channel}:{thread_ts or ts}"` anchors both the Slack reply thread and the Redis conversation-history key to the same value, so a multi-turn Slack thread shares memory the same way the web chat's `thread_id` does.
- **Slack outbound** (`slack/outbound.py`): posts a formatted transfer-completed alert to a Slack webhook. Silently no-ops (not an error) when no webhook is configured — this only matters in deployments that actually have Slack wired up.

## Resiliency

- **HMAC signature verification** on every inbound Slack event (`verify_slack_signature`) — request body + timestamp signed with the app's signing secret, checked with `hmac.compare_digest` (constant-time, avoids timing attacks), with a ±5 minute timestamp skew window to reject replayed requests.
- **Event deduplication**: an in-memory `seen_event_ids` set guards against Slack's at-least-once delivery retrying an event that was already handled — without this, a slow response could cause the same message to be answered twice.
- **`url_verification` challenge** handled inline, required for Slack's app-setup handshake.
- Runs banking actions as a **trusted-service caller** (`BACKEND_API_KEY`, not a per-user session) — there's no per-Slack-user login, so this path acts as a shared service identity, not a specific bank customer's session. This is a deliberate, documented scope boundary (see [`../docs/SECURITY.md`](../docs/SECURITY.md)), not an oversight — unlike the CopilotKit web chat, which resolves a real per-user `session_token`.

## Business rationale for the architecture

Per the ADR: Slack's request/reply volume and latency tolerance don't justify durable-workflow treatment, and MCP is the correct protocol for exposing one banking-intelligence tool to multiple MCP clients — so this path stays a simple, direct, in-process integration rather than picking up Temporal's retry/replay machinery the CopilotKit path needs for its higher-traffic, user-facing surface.
