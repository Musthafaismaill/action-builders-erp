# Action Builders ERP

I built this ERP for Action Builders Construction LLC to keep a project in one place, from the first BOQ right through to final closure. The idea is simple: less chasing spreadsheets and messages, more of the work visible in one system.

It is set up for a UAE construction company, so amounts are in AED and the finance side includes 5% UAE VAT.

## What it covers

The work is split into six stages:

1. **Planning and BOQ**: projects, sites, activities, BOQ revisions and material requirements.
2. **Procurement**: purchase requisitions, supplier quotes and purchase orders (LPOs).
3. **Inventory**: goods received notes (GRNs), warehouses, stock ledger, transfers and quarantine handling.
4. **Execution and quality**: employees, work orders, assignments, daily progress and inspections.
5. **Finance**: material reconciliation, subcontracts and certificates, client IPCs, supplier invoices and payment vouchers.
6. **Closure and governance**: approvals, audit events, project closure checks and reopening.

It also includes user accounts with role-based access, project-level permissions, segregation-of-duties checks, file attachments, and an audit trail for important actions.

## Tech stack

- **Frontend:** Next.js 15, React 19, TypeScript and Tailwind CSS
- **Backend:** FastAPI, SQLAlchemy and Alembic
- **Database:** PostgreSQL 16
- **Deployment:** Docker Compose with Caddy as the reverse proxy
- **Tests:** Pytest for the backend and Vitest for the frontend

## Project structure

```text
backend/    FastAPI application, database models, migrations and tests
frontend/   Next.js user interface
docs/       Backup and restore notes
scripts/    Backup, restore and secret-checking scripts
```

I kept the backend as one modular app instead of splitting it into separate services. The models and routes are grouped by area: core, planning, procurement, execution, finance and governance.

## Running it locally

You need Docker, Python and Node.js.

Start PostgreSQL:

```bash
docker compose up -d postgres
```

Set up and run the backend:

```bash
cd backend
cp .env.example .env
# Edit .env: set a strong JWT_SECRET and INITIAL_ADMIN_PASSWORD.
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8001
```

On Windows PowerShell, activate the virtual environment with `.venv\Scripts\Activate.ps1` instead.

In another terminal, run the frontend:

```bash
cd frontend
npm install
npm run dev
```

Then open <http://localhost:3000>. The API runs at <http://localhost:8001>, with health checks at `/api/v1/health` and `/api/v1/health/ready`.

Demo data is off by default. Set `SEED_DEMO_DATA=true` in `backend/.env` only if you want sample staff, materials, suppliers and a sample project.

## Tests

Backend tests use their own test database, so they do not write into the working database:

```bash
cd backend
pytest
```

Frontend tests:

```bash
cd frontend
npm test
npm run lint
```

## Production

`docker-compose.prod.yml` runs PostgreSQL, the backend, the frontend and Caddy together. Copy `.env.example` to `.env`, replace every placeholder secret, set the real domain and CORS origin, then start the stack:

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

The backend runs database migrations once on startup before starting its workers. Uploaded files and the database are kept in Docker volumes. Backup and restore steps are in [`docs/BACKUP_RESTORE.md`](docs/BACKUP_RESTORE.md), and the build history is recorded in [`PRODUCTION_BUILD.md`](PRODUCTION_BUILD.md).

## Current status

The main app, security controls, production packaging and backup scripts are done and were checked locally. It is not live on a cloud server yet. That step is still waiting for management approval.
