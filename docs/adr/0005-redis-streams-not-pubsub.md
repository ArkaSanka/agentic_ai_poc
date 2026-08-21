# ADR 0005: Redis Streams, not Pub/Sub, for the Temporal→sidecar progress bridge

## Status
Accepted

## Context
Temporal workflows aren't natively an HTTP stream, so `temporal_worker` needs a way to push per-node progress to `copilotkit_runtime` as the graph executes. The first implementation used Redis Pub/Sub: the worker `PUBLISH`ed progress events, the sidecar `SUBSCRIBE`d. This works, but Pub/Sub is fire-and-forget — if the sidecar isn't actively subscribed at the exact instant a message is published (a brief reconnect, a restart), that message is gone permanently, with no way to catch up.

## Decision
Use Redis Streams (`XADD`/`XREADGROUP`/`XACK`) instead. The worker `XADD`s progress entries to a per-run stream (`run-progress:<runId>`, `MAXLEN`-trimmed); the sidecar reads via a consumer group and acknowledges each entry after forwarding it. A sidecar that disconnects and reconnects resumes its consumer group from the last-acknowledged entry — nothing published during the gap is lost.

As a second, independent backstop, the sidecar also falls back to polling the workflow's own result via Temporal's query API if the stream never delivers a terminal event within a timeout.

## Consequences
- Slightly more code than Pub/Sub (tracking consumer group offsets, `MAXLEN` trimming so a stream doesn't grow unbounded past a completed run) — a small, well-understood tradeoff, not new infrastructure.
- `temporal_worker/tests/test_activities.py` verifies the full publish→consumer-group-read→ack cycle against a real Redis instance, including that entries arrive in order.
- This closes what was originally flagged as a Medium-likelihood risk in the implementation plan (a dropped Pub/Sub message causing a stuck chat UI) before it shipped, rather than discovering it in production.
