#!/usr/bin/env bash
set -euo pipefail

# Nightly backup script for Action Builders ERP (DB + uploaded evidence files + integrity manifest)
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/action-builders-erp}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT_DIR="${BACKUP_ROOT}/${STAMP}"
PG_CONTAINER="${PG_CONTAINER:-abc-erp-postgres}"
PG_USER="${POSTGRES_USER:-abc_erp}"
PG_DB="${POSTGRES_DB:-action_builders_erp}"
UPLOAD_VOLUME="${UPLOAD_VOLUME:-action-builders-erp_abc_uploads}"
BACKEND_CONTAINER="${BACKEND_CONTAINER:-abc-erp-backend}"

mkdir -p "${OUT_DIR}"

echo "[${STAMP}] Capturing schema revision & metadata manifest..."
ALEMBIC_HEAD="$(docker exec "${BACKEND_CONTAINER}" alembic current 2>/dev/null | tr '\n' ' ' || echo "unknown")"
cat > "${OUT_DIR}/manifest.txt" <<EOF
timestamp_utc=${STAMP}
postgres_container=${PG_CONTAINER}
postgres_db=${PG_DB}
upload_volume=${UPLOAD_VOLUME}
alembic_head=${ALEMBIC_HEAD}
EOF

echo "[${STAMP}] Dumping PostgreSQL database..."
docker exec "${PG_CONTAINER}" pg_dump -U "${PG_USER}" -Fc "${PG_DB}" > "${OUT_DIR}/db.dump"

echo "[${STAMP}] Archiving uploaded site/GRN attachments volume..."
docker run --rm -v "${UPLOAD_VOLUME}:/data:ro" -v "${OUT_DIR}:/backup" alpine:3.20 tar -czf /backup/uploads.tar.gz -C /data .

echo "[${STAMP}] Generating SHA256SUMS..."
(cd "${OUT_DIR}" && sha256sum db.dump uploads.tar.gz manifest.txt > SHA256SUMS)

if [ -n "${GPG_RECIPIENT:-}" ]; then
  echo "[${STAMP}] Encrypting backup artifacts with GPG for ${GPG_RECIPIENT}..."
  gpg --batch --yes --recipient "${GPG_RECIPIENT}" --encrypt "${OUT_DIR}/db.dump"
  gpg --batch --yes --recipient "${GPG_RECIPIENT}" --encrypt "${OUT_DIR}/uploads.tar.gz"
  rm -f "${OUT_DIR}/db.dump" "${OUT_DIR}/uploads.tar.gz"
fi

if [ -n "${RCLONE_REMOTE:-}" ]; then
  echo "[${STAMP}] Syncing backup directory to ${RCLONE_REMOTE}/${STAMP}..."
  rclone copy "${OUT_DIR}" "${RCLONE_REMOTE}/${STAMP}"
fi

echo "[${STAMP}] Pruning local backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_ROOT}" -mindepth 1 -maxdepth 1 -type d -mtime +"${RETENTION_DAYS}" -exec rm -rf {} +

echo "[${STAMP}] Backup complete: ${OUT_DIR}"
