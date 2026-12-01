#!/usr/bin/env sh
set -eu

echo "Running database schema migrations (alembic upgrade head)..."
alembic upgrade head

echo "Starting Uvicorn workers behind reverse proxy..."
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port 8001 \
  --workers "${UVICORN_WORKERS:-2}" \
  --proxy-headers \
  --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-172.16.0.0/12,10.0.0.0/8,127.0.0.1}"
