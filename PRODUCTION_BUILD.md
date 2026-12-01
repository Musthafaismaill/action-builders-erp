# Action Builders Construction ERP — Production Build & Hardening Record

**Repository Root:** `action-builders-erp/`  
**Architecture:** 3-Tier Modular Monolith behind Caddy Reverse Proxy (Next.js 15 Standalone UI + Multi-Worker FastAPI API + PostgreSQL 16 + Persistent Uploads Volume)  
**Target Capacity:** ~50–80 total staff (~15–30 concurrent users), AED currency & 5% UAE VAT workflows  
**Status:** Phases 1–4 implemented, code-review hardened, built in Next.js `standalone` production mode, and verified locally. Phase 5 (live cloud VPS deployment) is held pending management approval.

---

## 1. Architecture Shift & Workspace Consolidation

1. **Pivot from Frappe / ERPNext to a Dedicated Product:**
   - Evaluated `frappe/erpnext` (`frappe_docker` + custom configuration scripts under `action_builders_erp/`), then built a purpose-built standalone construction ERP focused strictly on the 6-stage construction lifecycle (Baseline/BOQ -> Demand/Procurement -> GRN/Inventory -> Execution/QC -> Cost/3-Way Match/IPC -> Closure/Governance).
   - Deleted legacy `action_builders_erp/` and `frappe_docker/` directories from `c:\Users\LENOVO\Desktop\ERP` so the project workspace contains only `action-builders-erp/` (plus editor config `.vscode/`).
2. **Modular Backend & Domain Model Layout (`backend/`):**
   - **42 SQLAlchemy Models** across 6 modules (`app/models/core.py`, `planning.py`, `procurement.py`, `execution.py`, `finance.py`, `governance.py`).
   - Versioned `/api/v1/*` HTTP routes across `auth_org.py`, `stage1_2.py`, `stage3_4.py`, `stage5_6.py`, `governance.py`, `files.py`, plus `/api/v1/health`, `/api/v1/health/ready`, `/metrics` (and deprecated `/api/*` backward-compatibility mounts) in `app/main.py`.
3. **Production Frontend Shell & Visual Identity (`frontend/`):**
   - Built with **Next.js 15.5.29**, **React 19.1.0**, **Tailwind CSS v4**, and **Lucide Icons**.
   - Configured `output: "standalone"` in `frontend/next.config.ts`.
   - Replaced generic styling with a tailored theme in `frontend/src/app/globals.css` and `layout.tsx` (warm stone canvas `#f5f2ec`, dark steel sidebar rail `#15191e`, copper `#c26d2d` and forest `#175c47` accents, `Plus Jakarta Sans` + `JetBrains Mono` fonts via `next/font/google`, `.tabular-nums` alignment).

---

## 2. Phase 1 — Clean Production Bootstrap, Test Isolation & Race-Free Migrations

### Clean Bootstrap vs. Demo Data (`backend/app/seed.py`, `backend/app/config.py`)
- Split database initialization in `seed.py` into two separate functions:
  - `bootstrap_production_org(db)`: Idempotently provisions only the core `Company` (`ABC` / `Action Builders Construction LLC`, `AED`), HQ branch (`HQ-DXB`), central stores (`WH-CENTRAL`, `WH-QUAR` and their `StorageLocation` rows), and **one initial `ADMIN` account** configured via `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD`, and `INITIAL_ADMIN_NAME`. Creates **0 projects**, **0 customers**, and **0 demo staff**.
  - `seed_demo_data(db)`: Populates sample staff, materials, suppliers, and `PRJ-2026-01` **only** when `SEED_DEMO_DATA=true` (`SEED_DEMO_DATA=false` by default in `config.py`, `backend/.env.example`, and `docker-compose.prod.yml`).

### Isolated Pytest Database (`backend/tests/conftest.py`)
- Added session-scoped `isolated_test_database` fixture configuring `DATABASE_URL` to `action_builders_erp_test` and `UPLOAD_DIR` to `./test_uploads` before importing `app.config` or `app.main`.
- Terminates active connections, drops and recreates `action_builders_erp_test` on each test run, and removes `test_uploads` on teardown so running tests never writes `TPRJ-*` test projects into the live/working database.

### Alembic Schema Management & Single-Run Startup (`backend/alembic/`, `backend/docker-entrypoint.sh`)
- Configured Alembic (`backend/alembic.ini`, `backend/alembic/env.py`) and generated the baseline schema revision `backend/alembic/versions/2a76bcdbe240_initial_schema.py` covering all **40 PostgreSQL tables**:
  - Core & Auth: `company`, `branch`, `customer`, `users`, `login_attempt`, `project`, `project_member`, `site`, `warehouse`, `storage_location`
  - Planning: `activity`, `boq_revision`, `boq_item`, `material`, `material_requirement`
  - Procurement & Inventory: `supplier`, `purchase_requisition`, `purchase_requisition_item`, `supplier_quote`, `purchase_order`, `purchase_order_item`, `grn`, `grn_item`, `stock_ledger`
  - Execution & QC: `employee`, `work_order`, `employee_assignment`, `daily_progress`, `inspection`
  - Finance & Closure: `material_reconciliation`, `subcontract`, `subcontract_certificate`, `client_ipc`, `supplier_invoice`, `payment_voucher`, `approval_request`, `approval_action`, `audit_event`, `project_closure`, `attachment`
- Set `AUTO_CREATE_TABLES="false"` in `docker-compose.prod.yml` and moved schema migration execution to `backend/docker-entrypoint.sh`: runs `alembic upgrade head` **once** before `exec uvicorn app.main:app --workers "${UVICORN_WORKERS:-2}"`, preventing DDL lock races between multiple Uvicorn workers on boot.
- Added `.gitattributes` (`*.sh text eol=lf`) so Linux container scripts (`docker-entrypoint.sh`, `scripts/backup.sh`) preserve LF line endings on Windows hosts.

---

## 3. Phase 2 — Authentication Security, Instant Lockout & Shared Rate Limiting

### Credential & Startup Safety (`backend/app/config.py`, `backend/app/services/auth.py`, `frontend/src/app/page.tsx`)
- Removed pre-filled default credentials and quick-login role demo buttons from the login form in `frontend/src/app/page.tsx`.
- Added `Settings.validate_production_safety()` called during FastAPI `lifespan` startup (`backend/app/main.py`): refuses to boot when `APP_ENV=production` if `JWT_SECRET` is still the default string or `< 32` characters, or if `INITIAL_ADMIN_PASSWORD` is still `Admin@123`.
- Enforced password hashing with PBKDF2-HMAC-SHA256 (`120,000` iterations, 16-byte random salt, `hmac.compare_digest` verification) and `validate_password_strength()` (minimum 8 characters, at least 3 character classes among uppercase, lowercase, digit, symbol).

### Instant Session Revocation (`token_version` + `is_active`)
- Added `token_version` (`User`) and embedded `"tv"` inside HS256 JWT tokens (`create_access_token` in `backend/app/services/auth.py`).
- `get_current_user` queries PostgreSQL on every authenticated call to enforce both `user.is_active` and `token_tv == user.token_version`, rejecting deactivated or stale-session tokens with HTTP `401`.
- `token_version` increments automatically (and logs an `AuditEvent`) on:
  - User deactivation, role change, or Admin password reset (`PATCH /api/org/users/{user_id}`)
  - User self-service password change (`POST /api/org/change-password`), returning a rotated token only to the caller changing their password.

### Strict User Administration (`backend/app/routers/auth_org.py`, `frontend/src/components/GovernanceAndMasters.tsx`)
- Restricted `POST /api/org/users` and `PATCH /api/org/users/{user_id}` strictly to `require_roles("ADMIN")` (closing a privilege-escalation vector where `MANAGEMENT_APPROVER` previously could manage users or reset `ADMIN` passwords).
- Added guards preventing the active `ADMIN` from deactivating or demoting their own logged-in account.
- Updated `UsersAndMastersView` (`isUserAdmin = currentUser.role === "ADMIN"`) so `+ Add` and `Manage` user controls appear only for `ADMIN`, while all authenticated users can change their own password via the sidebar password dialog (`handleChangePassword`).

### Shared PostgreSQL Rate Limiting & Proxy Headers (`backend/app/services/auth.py`, `backend/docker-entrypoint.sh`)
- Implemented PostgreSQL-backed rate limiting using `login_attempt` (`rate_key`, `failed_count`, `window_started_at`, `locked_until`) so limits are shared across Uvicorn workers without requiring Redis.
- Tracks both per-IP+email buckets (`LOGIN_MAX_ATTEMPTS=5` failures / `LOGIN_WINDOW_MINUTES=5` mins) and per-IP buckets (`4x` multiplier), logging `LOGIN_RATE_LIMITED` audit events and returning HTTP `429`, and clears the `ip_email` failure counter on valid login.
- Configured Uvicorn with `--proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-172.16.0.0/12,10.0.0.0/8,127.0.0.1}"` so `extract_client_ip()` reads the real client IP forwarded by Caddy rather than Caddy's Docker bridge IP.

---

## 4. Phase 3 — Strict RBAC, Segregation of Duties & Project-Level Scoping

### Role-Based Access Control (`VALID_ROLES` in `backend/app/services/auth.py`)
- Enforced `require_roles(...)` across the backend routers (`auth_org.py`: 10, `governance.py`: 2, `stage1_2.py`: 14, `stage3_4.py`: 11, `stage5_6.py`: 19) covering the 10 system roles (`ADMIN`, `MANAGEMENT_APPROVER`, `PROJECT_MANAGER`, `ESTIMATOR_QS`, `SITE_ENGINEER`, `SITE_SUPERVISOR`, `PROCUREMENT_OFFICER`, `STOREKEEPER`, `QA_QC_INSPECTOR`, `FINANCE`).
- Synchronized frontend navigation (`NAV_ITEMS` + `canAccessTab` in `page.tsx`) and view action buttons across `GovernanceAndMasters.tsx`, `Stages12.tsx`, `Stages34.tsx`, and `Stages56.tsx`.

### Segregation of Duties (`enforce_segregation_of_duties` in `backend/app/services/workflow.py`)
- Tracked creators on commercial/execution documents and blocked self-approval (`creator_id == actor.user_id` returns HTTP `403`) on:
  - `POST /api/stage12/boqs/{boq_revision_id}/decision`
  - `POST /api/stage12/prs/{pr_id}/decision`
  - `POST /api/stage12/lpos/{po_id}/decision`
  - `POST /api/stage34/work-orders/{work_order_id}/approve`
- Bypassed only for `ADMIN`, `MANAGEMENT_APPROVER`, or if `ALLOW_PM_SELF_APPROVAL=true` (`false` by default).

### Project Assignment Isolation (`ProjectMember` & `workflow.py`)
- Added `project_member` table and assignment endpoints (`GET/POST/DELETE /api/org/projects/{project_id}/members`) plus the Team Access drawer in `Stages12.tsx`.
- Global visibility retained only for `GLOBAL_PROJECT_ROLES = {"ADMIN", "MANAGEMENT_APPROVER", "FINANCE"}`; all other roles are restricted via `get_accessible_project_ids`, `ensure_project_access`, `resolve_scoped_project_ids`, `apply_project_filter`, and `ensure_project_editable` (which also enforces `409 Conflict` mutations guard on `CLOSED_READ_ONLY` projects).

---

## 5. Phase 4 — Production Packaging, Reverse Proxy, Hardened Uploads & Backups

### Docker Compose Stack & Containers
- **`docker-compose.prod.yml`:**
  - `postgres` (`postgres:16-alpine` with healthcheck, `abc_pg_data` volume, no host-exposed port `5432`, `internal` network only).
  - `backend` (`backend/Dockerfile`: `python:3.11-slim`, non-root `appuser`, `abc_uploads` volume mounted at `/app/uploads`, `APP_ENV=production`, `UVICORN_WORKERS=2`, `MAX_UPLOAD_MB=10`).
  - `frontend` (`frontend/Dockerfile`: multi-stage `node:20-alpine` `deps` -> `builder` -> `runner` copying `.next/standalone`, `.next/static`, and `public`, non-root `nextjs` user, `NEXT_PUBLIC_API_URL=""` for same-origin API calls).
  - `caddy` (`caddy:2-alpine` exposing ports `80` and `443`, persistent `caddy_data` and `caddy_config` volumes).
  - Configured JSON log rotation (`max-size: "10m"`, `max-file: "3"`) on every service and added `.env.example` + `backend/.env.example`.
  - Added `backend/.dockerignore` and `frontend/.dockerignore` so `.venv`, `node_modules`, `.next`, `.env*`, uploads, and `.git` are excluded from build contexts.
- **`Caddyfile`:**
  - Automatic TLS for `${ERP_DOMAIN:localhost}`, `zstd`/`gzip` compression, security headers (`X-Content-Type-Options "nosniff"`, `X-Frame-Options "DENY"`, `Referrer-Policy "strict-origin-when-cross-origin"`), and `request_body { max_size 10MB }` on `@api` routes (`/api/*`, `/docs`, `/docs/*`, `/openapi.json`) proxied to `backend:8001`, with `/` proxied to `frontend:3000`.

### Hardened File Upload & Authorized Blob Downloads (`backend/app/routers/files.py`, `stage3_4.py`, `frontend/src/lib/api.ts`)
- **Upload Validation (`POST /api/files/upload`):**
  - Verifies project edit permission (`ensure_project_editable`), enforces empty-file check and `MAX_UPLOAD_MB=10` size cap (`413`), inspects file **magic bytes** (`_sniff_magic_type`: JPEG, PNG, WebP, PDF only — rejecting spoofed extensions with `400`), stores files under generated UUIDv4 names (`{uuid4().hex}{ext}`) inside resolved `UPLOAD_DIR` (guarding against path traversal), persists `Attachment` rows, and writes `UPLOAD_FILE` audit events.
- **Cross-Project Attachment Guard (`_validate_attachment_project` in `backend/app/routers/stage3_4.py`):**
  - Validates attachment ownership before linking `photo_ref` / `evidence_ref` on GRNs and Daily Progress create/resubmit (`400` if invalid or owned by a different project).
- **Authorized Download & Frontend Blob Rendering (`GET /api/files/{attachment_id}`, `openAttachment` in `api.ts`):**
  - Verifies `ensure_project_access(db, user, att.project_id)` before serving files with `X-Content-Type-Options: nosniff` and `Content-Disposition: inline`.
  - Frontend `openAttachment()` fetches `/api/files/*` with the `Authorization: Bearer ...` header, opens an object `Blob` URL, and revokes it after 60s.

### Database + Upload Volume Backup Script (`scripts/backup.sh`)
- Executes `pg_dump -Fc` from `abc-erp-postgres` into `${OUT_DIR}/db.dump` and archives `action-builders-erp_abc_uploads` into `${OUT_DIR}/uploads.tar.gz` so DB records and site/GRN attachments stay synchronized.
- Supports optional off-site sync via `rclone` (`RCLONE_REMOTE`) and prunes local backups older than `RETENTION_DAYS` (default `30` days).

---

## 6. Code-Review Hardening & UI Reliability Fixes

Following implementation of Phases 1–4, 11 targeted review passes hardened concurrency, state isolation, validation, and accessibility across the frontend and backend:

| Area | File | Key Hardening Fixes Implemented |
|---|---|---|
| **Auth / `401` Race Guard** | `frontend/src/lib/api.ts` | Updated `parseErrorResponse`, `apiFetch`, `apiUploadFile`, and `openAttachment` to pass `requestToken`; clears `localStorage` and dispatches `abc-auth-expired` only when `requestToken === getToken()`, preserving newer replacement sessions on concurrent login/password rotation while still rejecting the failed promise. |
| **Session & Cross-Tab State** | `frontend/src/app/page.tsx` | Added `closePasswordDrawer()` + `resetSessionState(clearStorage)` (clearing `curPw`, `newPw`, drawer state, cached bundles, and `selectedProjectId`); added `window` `storage` reconciliation across tabs without wiping newly written sessions; introduced `accountEpoch` + `accountEpochRef` and keyed stage components by `${user.user_id}:${accountEpoch}` to clear all drafts on account switches (including `selectedProjectId === null`); guarded `loadWorkspace` / `isStale()` with `expectedAccount` (`{ userId, epoch }`), `loadSeqRef`, cancellation, and current `getToken()` so same-account token rotations still refresh while cross-account/stale callbacks are rejected. |
| **Modal Accessibility** | `frontend/src/components/ui.tsx` | Converted `Drawer` into an accessible modal (`role="dialog"`, `aria-modal="true"`, `aria-labelledby`, `aria-describedby`), initial focus placement, `Tab`/`Shift+Tab` trap + background `focusin` containment, IME-safe `Escape` dismissal (`isComposing` / `keyCode === 229` guard), and opener focus restoration on close. |
| **Stage 1 & 2 Baseline / Sourcing** | `frontend/src/components/Stages12.tsx` | Unused BOQ line number allocation (`addBoqLine`); separate create vs. revise BOQ drafts (`openNewBoq`/`openRevise`); project-scoped WBS predecessor, BOQ activity, and PR selectors with consistency validation; synchronized material selector defaults; separated member mutation confirmation from reload failure/stale handling (`mutateAndReloadMembers`); separated `isCurrentAccountSessionActive()` from `mountedRef` inside `completeCurrentAccountWrite` so `onRefresh()` runs after unmount when the same user remains signed in; unified `drawerGenRef` (`openDrawer`/`closeDrawer`/`completeDrawerWrite`) guarding draft clearing & drawer closing across project, site, activity, and BOQ submissions. |
| **Stage 3 & 4 Inventory / Execution** | `frontend/src/components/Stages34.tsx` | Required distinct `fromL` and `toL` locations on `submitTransfer`; added `Load More` stock ledger pagination (`ledgerLimit`, `+20` rows) while preserving total transaction count; filtered Work Order activities by effective project and validated on `createWo`; scoped `handleGrnFileUpload` and `handleEvidenceUpload` completions to `(project, draft, target, uploadSeq)` and blocked form submission while an upload is active. |
| **Stage 5 & 6 Finance / Closure** | `frontend/src/components/Stages56.tsx` | Replaced hardcoded variance/IPC notes with required input drawers (`approveVariance`, `submitIpcQuery`) while preserving draft state when `decideIpc` fails; added `returned_qty` and `damage_qty` inputs with live variance calculation in `postRecon`; scoped 3-way match `eligibleGrns` to accepted GRNs under the selected LPO (`postSupplierInvoice`); required explicit supplier selection for non-invoice payments (`submitOutgoingPayment`); tracked pending owner (`scanningProjId`) separately from result validity in `scanExceptions`; keyed closure attestations/waiver per selected project (`closeProject`). |
| **Masters & User Admin** | `frontend/src/components/GovernanceAndMasters.tsx` | Reset `uRole` to `"PROJECT_MANAGER"` in the `+ Add` user callback while keeping target roles intact in `openEditUser`; gated duplicate submissions and guarded all form/drawer completion resets with `drawerInstanceRef` / `pendingInstanceId`. |
| **Attachment Reuse Validation** | `backend/app/routers/stage3_4.py` | Enforced `_validate_attachment_project` across GRNs and Daily Progress (create + resubmit) to block cross-project `/api/files/{id}` references (`HTTP 400`). |

---

## 7. Verification & Build Results Observed

| Check | Command / Target | Observed Result |
|---|---|---|
| **Backend E2E & Security Suite** | `.\.venv\Scripts\python.exe -m pytest -v` (in `backend/`, against isolated `action_builders_erp_test`) | **19/19 passed** (`test_e2e.py`, `test_security_rbac.py`, `test_migrations.py`, `test_middleware_observability.py`, `test_versioning_pagination.py`, `test_idempotency.py`) |
| **Frontend Unit & Modal Tests** | `npm --prefix frontend test` (`vitest run`) | **9/9 passed** (`api.test.ts` + `RbacDeniedModal.test.tsx`) |
| **Frontend Linter** | `npm --prefix frontend run lint` | **Passed** (`eslint`, exit code `0`) |
| **Frontend Production Build** | `npm --prefix frontend run build` (`next build --turbopack`) | **Passed** (Next.js `15.5.29` standalone output built, `5/5` static pages generated, exit code `0`) |
| **Production Compose Config** | `docker compose --env-file .env.example -f docker-compose.prod.yml config --quiet` | **Passed** (exit code `0`) |
| **Standalone Asset Packaging & Runtime** | Copied `.next\static` to `.next\standalone\.next\static`; ran `node .next\standalone\server.js` | **Ready**, `http://localhost:3000` returned **HTTP `200`** |
| **Backend Runtime Health** | `uvicorn app.main:app --host 0.0.0.0 --port 8001` backed by `abc-erp-postgres` (`postgres:16-alpine`) | `GET http://localhost:8001/api/v1/health/ready` returned `{"status":"ready","database":"ok","uploads_dir":"ok"}` |
| **Earlier Browser UI QA Pass** | Chrome DevTools pass on `http://localhost:3000` *(prior to Section 6 & 9 updates)* | Verified 0-project empty-state rendering across all 9 tabs & 6 Masters subtabs, role-filtered UI & project scoping for `SITE_ENGINEER`, and self password change + immediate `401` lockout on deactivation |

---

## 8. Production-Readiness Hardening (API v1, Middleware, CI/CD & DR)

Added full enterprise production controls closing all 12 audit items:
1. **Git Hygiene & Fail-Closed Config:** Added root `.gitignore` excluding `backend/.venv/`, `frontend/node_modules/`, `.next/`, `uploads/`, and `.env*`; removed nested `frontend/.git`; consolidated git repo at `action-builders-erp/`; defaulted `AUTO_CREATE_TABLES=False` and `JWT_SECRET=""` (ephemeral in `development`/`testing`, hard-enforced >=32 chars non-placeholder at `Settings` load time in `staging`/`production`).
2. **Observability & Request Validation (`backend/app/middleware/`):** Added `ObservabilityMiddleware` (JSON structured logs, `X-Request-ID` correlation, Prometheus `/metrics`, PostgreSQL + upload-dir `/api/v1/health/ready`) and `RequestValidationMiddleware` (`1 MB` JSON body cap, `MAX_UPLOAD_MB` upload cap, strict `Content-Type` `415`, query length `414`, and security headers).
3. **Global Rate Limiting & Idempotency:** Added PostgreSQL tables `api_rate_limit` (`b1e2a3c4d501`) and `idempotency_record` (`c2f3b4d5e602`) via Alembic; enforced multi-worker sliding-window limits (`180/min` reads, `60/min` writes, `20/min` uploads) and `Idempotency-Key` deduplication across mutations.
4. **API Versioning (`/api/v1`) & Pagination:** Mounted all routers under canonical `/api/v1/*` with `Deprecation` + `Link` headers on legacy `/api/*`; added bounded `limit`/`offset` (`{ items, total, limit, offset, has_more }`) across list endpoints and bundle caps, wired to frontend pagination controls.
5. **CI/CD & Backup/Restore Strategy:** Added `.github/workflows/ci.yml` (`backend-qa`, `frontend-qa`, `container-smoke`), `docs/BACKUP_RESTORE.md` (RPO/RTO SLAs), `SHA256SUMS` + Alembic manifest inside `scripts/backup.sh`, `scripts/restore.sh`, and `scripts/verify-backup.sh`.

---

## 9. Remaining Phase 5 Launch Steps (Pending Management Approval)

1. Create production `.env` from `.env.example` with a strong `POSTGRES_PASSWORD`, a 32+ character random `JWT_SECRET`, a rotated `INITIAL_ADMIN_PASSWORD`, and production `ERP_DOMAIN` / `CORS_ORIGINS` (`APP_ENV=production`, `SEED_DEMO_DATA=false`, `AUTO_CREATE_TABLES=false`).
2. Provision the cloud host (UAE region recommended for lowest site latency and UAE PDPL data residency, or configure a DPA for cross-border hosting), restrict firewall (`ufw`: ports `22`, `80`, `443` only), and enforce SSH key-only login.
3. Launch the containerized stack via `docker compose -f docker-compose.prod.yml up -d --build`.
4. Schedule `scripts/backup.sh` via cron with `RCLONE_REMOTE` configured and complete a test restore of `db.dump` + `uploads.tar.gz` before onboarding staff.
