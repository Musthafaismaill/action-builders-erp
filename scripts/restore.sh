#!/usr/bin/env bash
set -euo pipefail

# Restore Action Builders ERP PostgreSQL database + attachments volume from a verified backup snapshot.
# Usage: ./scripts/restore.sh /var/backups/action-builders-erp/20261201_020000 [--yes]

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <backup_dir> [--yes]" >&2
  exit 1
fi

BACKUP_DIR="$1"
CONFIRM="${2:-}"
PG_CONTAINER="${PG_CONTAINER:-abc-erp-postgres}"
BACKEND_CONTAINER="${BACKEND_CONTAINER:-abc-erp-backend}"
PG_USER="${POSTGRES_USER:-abc_erp}"
PG_DB="${POSTGRES_DB:-action_builders_erp}"
UPLOAD_VOLUME="${UPLOAD_VOLUME:-action-builders-erp_abc_uploads}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"

if [ ! -f "${BACKUP_DIR}/db.dump" ] || [ ! -f "${BACKUP_DIR}/uploads.tar.gz" ]; then
  echo "Error: ${BACKUP_DIR} must contain db.dump and uploads.tar.gz (decrypt .gpg files first if encrypted)." >&2
  exit 1
fi

if [ -f "${BACKUP_DIR}/SHA256SUMS" ]; then
  echo "[restore] Verifying SHA-256 integrity checksums..."
  (cd "${BACKUP_DIR}" && sha256sum -c SHA256SUMS)
fi

if [ "${CONFIRM}" != "--yes" ]; then
  echo "WARNING: This will overwrite database '${PG_DB}' and volume '${UPLOAD_VOLUME}'."
  printf "Type 'RESTORE' to continue: "
  read -r answer
  if [ "${answer}" != "RESTORE" ]; then
    echo "Aborted."
    exit 1
  fi
fi

echo "[restore] Stopping backend container to avoid active writes..."
docker compose -f "${COMPOSE_FILE}" stop backend || docker stop "${BACKEND_CONTAINER}" || true

echo "[restore] Restoring PostgreSQL dump into '${PG_DB}'..."
docker exec -i "${PG_CONTAINER}" pg_restore -U "${PG_USER}" -d "${PG_DB}" --clean --if-exists --no-owner < "${BACKUP_DIR}/db.dump"

echo "[restore] Restoring uploads volume '${UPLOAD_VOLUME}'..."
docker run --rm -v "${UPLOAD_VOLUME}:/data" -v "${BACKUP_DIR}:/backup:ro" alpine:3.20 sh -c "rm -rf /data/* && tar -xzf /backup/uploads.tar.gz -C /data"

echo "[restore] Running forward schema check & restarting backend..."
docker compose -f "${COMPOSE_FILE}" up -d backend

echo "[restore] Polling readiness endpoint..."
for _ in $(seq 1 30); do
  if docker exec "${BACKEND_CONTAINER}" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/api/v1/health/ready').read()" >/dev/null 2>&1; then
    echo "[restore] Restore verified: backend & database ready."
    exit 0
  fi
  sleep 2
done

echo "Error: Backend did not report ready within 60s after restore." >&2
exit 1
