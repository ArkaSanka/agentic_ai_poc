#!/usr/bin/env bash
# EC2 user-data bootstrap script for SimpleBank AI.
# Target: Ubuntu 22.04+ or Amazon Linux 2023, t3.large (8GB) minimum —
# this stack runs 11 containers (Postgres, Qdrant, Redis, Temporal+UI, and
# six app services); see docs/RUNBOOK.md for the sizing rationale.
set -euo pipefail

REPO_URL="${REPO_URL:?Set REPO_URL to this repo's git URL before running}"
APP_DIR="/opt/simplebank-ai"

# --- Docker + Compose plugin ---
if ! command -v docker >/dev/null 2>&1; then
    curl -fsSL https://get.docker.com | sh
    systemctl enable --now docker
fi

if ! docker compose version >/dev/null 2>&1; then
    echo "Docker Compose plugin missing — install docker-compose-plugin for this distro." >&2
    exit 1
fi

# --- nginx (TLS termination happens here in production — see docs/RUNBOOK.md) ---
if ! command -v nginx >/dev/null 2>&1; then
    (apt-get update -y && apt-get install -y nginx) || (dnf install -y nginx)
fi

# --- Clone / update the app ---
if [ ! -d "$APP_DIR" ]; then
    git clone "$REPO_URL" "$APP_DIR"
else
    git -C "$APP_DIR" pull
fi

cd "$APP_DIR"

if [ ! -f .env ]; then
    echo "No .env found — copy .env.example to .env and fill in real secrets before continuing." >&2
    exit 1
fi

cp infra/nginx/simplebank.conf /etc/nginx/sites-available/simplebank.conf
ln -sf /etc/nginx/sites-available/simplebank.conf /etc/nginx/sites-enabled/simplebank.conf
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl restart nginx

docker compose -f infra/docker-compose.yml --env-file .env up -d --build

echo "Stack starting. Check status with: docker compose -f infra/docker-compose.yml ps"
echo "Run the Qdrant ingestion job once services are healthy:"
echo "  docker compose -f infra/docker-compose.yml --env-file .env run --rm ingest"
