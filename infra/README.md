# infra

Deployment definition: the 11-container Docker Compose stack, the nginx reverse proxy, and the EC2 bootstrap script that ties them together for a single-instance production deployment.

## What's here

- **`docker-compose.yml`** — every service (Postgres, Qdrant, Redis, Temporal + Temporal UI, Jaeger, `backend`, `mcp_server`, `temporal_worker`, `copilotkit_runtime`, `frontend`, plus a one-shot `ingest` job) on one `simplebank` bridge network.
- **`nginx/simplebank.conf`** — single-domain, path-based reverse proxy. Only the genuinely public-facing services are fronted (`frontend` at `/`, `backend` at `/api/`, `mcp_server` at `/slack/`); Postgres/Qdrant/Redis/Temporal stay on the internal Compose network, never exposed.
- **`ec2_bootstrap.sh`** — user-data script for a fresh EC2 instance: installs Docker + nginx, clones the repo, wires up the nginx config, and brings the stack up via `docker compose --env-file .env up -d --build`.

## Resiliency / operational notes

- **Startup ordering via healthchecks.** `backend`, `postgres`, `qdrant`, and `redis` all have healthchecks; dependents use `depends_on: condition: service_healthy` rather than a bare `depends_on`, so e.g. `backend` won't start accepting traffic before Postgres is actually ready to serve queries, not just before its container process has started.
- **`ingest` is one-shot, not part of the normal boot sequence** (`restart: "no"`) — it embeds `data/policy_docs/*.md` into Qdrant and is meant to be re-run manually (`docker compose run --rm ingest`) only when the policy docs actually change, not on every stack restart.
- Every app service picks up `OTEL_EXPORTER_OTLP_ENDPOINT`/`OTEL_SERVICE_NAME` pointed at the `jaeger` container, so distributed tracing is live by default in this compose stack without any extra setup.

## Known gaps (single-instance topology)

This deployment target is honestly a single EC2 box, not a highly-available cluster — documented as a deliberate, acknowledged constraint rather than an oversight (see [`../docs/RUNBOOK.md`](../docs/RUNBOOK.md)):

- **No restart policies** on any service in `docker-compose.yml` — a crashed container doesn't come back on its own.
- **No resource limits** — one runaway container can starve the rest of the stack on a single host.
- **No managed database / backup job** — Postgres/Qdrant/Redis all persist to local Docker volumes on the one instance; losing the instance or its EBS volume means losing the data, with no automated backup in place.
- **nginx is HTTP-only as shipped** — TLS termination (`certbot --nginx`, per the RUNBOOK) is a manual step for a real deployment, not automated here.
- **`BACKEND_API_KEY` must be set** in the environment (`.env`) for `backend`'s per-user ownership enforcement to be active on the trusted-service auth path — see `backend/README.md`.
