# Runbook

## Instance sizing

This stack runs **11 containers**: Postgres, Qdrant, Redis, Temporal (+ Temporal UI), Jaeger, and six application services. Recommend **t3.large (8GB RAM) minimum** — not t3.micro/small. If it doesn't fit comfortably, the honest fallback is splitting Temporal (server + `temporal_worker`) onto a second instance rather than pretending one micro box handles it.

## First-time EC2 deploy

```bash
export REPO_URL=<this repo's git URL>
sudo REPO_URL=$REPO_URL infra/ec2_bootstrap.sh
```

The script installs Docker + Compose + nginx, clones the repo to `/opt/simplebank-ai`, and expects a `.env` file to already exist there (copy `.env.example`, fill in real secrets — the script refuses to start without one). It then:
1. Installs `infra/nginx/simplebank.conf` and reloads nginx (TLS termination happens here — see below).
2. Runs `docker compose up -d --build`.

After the stack is healthy, seed the vector store once:
```bash
docker compose -f infra/docker-compose.yml --env-file .env run --rm ingest
```

And create the read-only Postgres role the Text-to-SQL node depends on (see ADR 0003):
```bash
docker compose exec backend python -m scripts.create_readonly_role
```
Set `READONLY_DB_PASSWORD` in `.env` before running this in production — the script's default is a placeholder, not a secret.

## TLS

`infra/nginx/simplebank.conf` as shipped is HTTP-only, suitable for local dev and the Slack Events API's `ngrok`-tunneled dev flow. Slack's Events API requires a public HTTPS endpoint in production — terminate TLS in nginx (e.g. via `certbot --nginx`) before pointing a real Slack app at this deployment.

## Rolling back

```bash
cd /opt/simplebank-ai
git log --oneline -5          # find the commit to roll back to
git checkout <commit>
docker compose -f infra/docker-compose.yml --env-file .env up -d --build
```

Database migrations are additive-only in this codebase (no destructive Alembic downgrades are provided) — a rollback that depends on schema changes needs a manual review before proceeding.

## Secrets rotation

- `BACKEND_API_KEY` — update in `.env`, restart `backend`. Any client (temporal_worker, mcp_server via ai_engine's banking node) using the old key gets `401` until redeployed with the new value.
- `READONLY_DB_PASSWORD` — re-run `create_readonly_role.py` (it `ALTER ROLE`s if the role already exists), update `.env`, restart `temporal_worker` and `mcp_server`.
- `SLACK_SIGNING_SECRET` / `SLACK_BOT_TOKEN` — rotate in the Slack app config first, then update `.env` and restart `mcp_server`.
- `OPENAI_API_KEY` / `EXA_API_KEY` — update `.env`, restart every service that calls the LLM/search directly (`mcp_server`, `temporal_worker`, `ingest`).

## Reading a trace in Jaeger

1. Open the Jaeger UI (`:16686`, internal-only in production — use an SSH tunnel or VPN).
2. Search by `service` (`backend`, `mcp-server`, `temporal-worker`, `copilotkit-runtime`) or by a known `traceId` if you have one from an error log.
3. A full CopilotKit chat-turn trace spans: `copilotkit-runtime` (HTTP span) → Temporal workflow/activity spans → LangGraph node spans (`router`, `rag_documents`, `text_to_sql`, `simplebank_service`, or `web_search`) → `backend` HTTP + SQL spans, all under one trace ID.
4. Account IDs and balances show as `[REDACTED]` in span attributes by design (see ADR 0007) — this is not a bug; use the application's own logs or the database directly for that level of detail.

## Common issues

| Symptom | Likely cause | Fix |
|---|---|---|
| `mcp_server` unreachable on its published port | FastMCP defaults to binding `127.0.0.1`, not `0.0.0.0` | Already fixed in `mcp_server/server.py` (`host="0.0.0.0"` is explicit) — if this regresses, check that flag first |
| `copilotkit_runtime` crashes on first request | Missing compiled `dist/` (production image runs `node dist/server.js`, not `tsx`) | Rebuild: `docker compose build copilotkit_runtime` |
| `ingest` service exits non-zero | Missing/invalid `OPENAI_API_KEY` | Expected in a key-less dev environment; set a real key and re-run `docker compose run --rm ingest` |
| Text-to-SQL queries fail with `permission denied` | Working as intended if the query was a write attempt (ADR 0003) | If a legitimate `SELECT` fails, check the readonly role was actually granted access — re-run `create_readonly_role.py` |
