#!/usr/bin/env bash
set -euo pipefail

# Non-destructive restore verification drill into an isolated temporary DB and temp directory.
# Usage: ./scripts/verify-backup.sh /var/backups/action-builders-erp/20261201_020000

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <backup_dir>" >&2
  exit 1
fi

BACKUP_DIR="$1"
PG_CONTAINER="${PG_CONTAINER:-abc-erp-postgres}"
PG_USER="${POSTGRES_USER:-abc_erp}"
VERIFY_DB="abc_restore_verify_$(date -u +%s)"
TMP_UPLOADS="$(mktemp -d)"

cleanup() {
  rm -rf "${TMP_UPLOADS}"
  docker exec "${PG_CONTAINER}" psql -U "${PG_USER}" -d postgres -c "DROP DATABASE IF EXISTS ${VERIFY_DB};" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "[verify] Checking SHA256SUMS..."
(cd "${BACKUP_DIR}" && sha256sum -c SHA256SUMS)

echo "[verify] Extracting uploads archive to ${TMP_UPLOADS}..."
tar -xzf "${BACKUP_DIR}/uploads.tar.gz" -C "${TMP_UPLOADS}"
FILE_COUNT="$(find "${TMP_UPLOADS}" -type f | wc -l)"

echo "[verify] Test-restoring db.dump into temporary DB '${VERIFY_DB}'..."
docker exec "${PG_CONTAINER}" psql -U "${PG_USER}" -d postgres -c "CREATE DATABASE ${VERIFY_DB};"
docker exec -i "${PG_CONTAINER}" pg_restore -U "${PG_USER}" -d "${VERIFY_DB}" --no-owner < "${BACKUP_DIR}/db.dump"

PROJECT_COUNT="$(docker exec "${PG_CONTAINER}" psql -U "${PG_USER}" -d "${VERIFY_DB}" -tAc "SELECT count(*) FROM project;")"
ALEMBIC_REV="$(docker exec "${PG_CONTAINER}" psql -U "${PG_USER}" -d "${VERIFY_DB}" -tAc "SELECT version_num FROM alembic_version;")"

echo "[verify] PASSED — alembic=${ALEMBIC_REV}, projects=${PROJECT_COUNT}, uploaded_files=${FILE_COUNT}"
