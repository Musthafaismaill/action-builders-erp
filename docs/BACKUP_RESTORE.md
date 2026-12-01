# Backup, Restore & Disaster Recovery Runbook

## 1. Recovery Objectives (SLA)

| Tier | Schedule | RPO (Max Data Loss) | RTO (Max Recovery Time) | Retention |
|---|---|---|---|---|
| **Standard Production** | Nightly at `02:00 UTC` + pre-deploy manual snapshot | **<= 24 hours** | **<= 2 hours** | 30 days local, 90 days off-site (`RCLONE_REMOTE`) |
| **High-Frequency Add-On** | Hourly DB-only cron + nightly full volume sync | **<= 1 hour** | **<= 2 hours** | 7 days hourly DB, 30 days nightly full |

**Synchronization Rule:** Database records (`attachment`, `grn.photo_ref`, `daily_progress.evidence_ref`) reference UUID-named files stored on the `abc_uploads` Docker volume. Always back up and restore `db.dump` and `uploads.tar.gz` **from the same snapshot directory**.

---

## 2. Automated Scheduled Backup Setup

1. Copy `scripts/backup.sh` onto the host (LF line endings preserved via `.gitattributes`) and ensure executable bit:
   ```bash
   chmod +x scripts/backup.sh scripts/restore.sh scripts/verify-backup.sh
   ```
2. Configure off-site encrypted sync (`rclone` + optional `GPG_RECIPIENT`) and add root/deploy cron:
   ```cron
   0 2 * * * RCLONE_REMOTE="s3-crypt:abc-erp-backups" RETENTION_DAYS=30 /opt/action-builders-erp/scripts/backup.sh >> /var/log/abc-erp-backup.log 2>&1
   ```
3. Each snapshot directory (`/var/backups/action-builders-erp/<YYYYMMDD_HHMMSS>/`) contains:
   - `db.dump` — PostgreSQL custom-format compressed dump (`pg_dump -Fc`)
   - `uploads.tar.gz` — Archive of `/app/uploads` evidence files
   - `manifest.txt` — UTC timestamp, DB name, and current Alembic schema revision
   - `SHA256SUMS` — Integrity checksums verified prior to every restore

---

## 3. Restore Procedure (Single-Host Recovery)

If recovering onto a fresh VPS:
1. Provision Docker + `.env` (must retain the original `POSTGRES_USER`, `POSTGRES_DB`, `JWT_SECRET`, and domain config).
2. Start PostgreSQL only (`docker compose -f docker-compose.prod.yml up -d postgres`).
3. Download the latest matching snapshot (`rclone copy s3-crypt:abc-erp-backups/<STAMP> /var/backups/action-builders-erp/<STAMP>`).
4. Decrypt `.gpg` files if `GPG_RECIPIENT` was enabled.
5. Run the atomic restore script:
   ```bash
   ./scripts/restore.sh /var/backups/action-builders-erp/<STAMP> --yes
   ```
6. Confirm `/api/v1/health/ready` returns `{"status":"ready","database":"ok","uploads_dir":"ok"}` and spot-check a recent GRN/Progress attachment download in the UI.

---

## 4. Non-Destructive Restore Verification Drill (Monthly)

Run the non-destructive verification script once a month (and after any major schema migration) to prove backups are actually restorable:

```bash
./scripts/verify-backup.sh /var/backups/action-builders-erp/<LATEST_STAMP>
```

The script verifies `SHA256SUMS`, unpacks `uploads.tar.gz` into a temporary folder, restores `db.dump` into an isolated temporary PostgreSQL database, checks `alembic_version` and `project` counts, and cleans up all temporary artifacts automatically.
