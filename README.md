# VitaNex — Remote Patient Monitoring and Clinical Data Platform

**Team Cognix 3.0**

VitaNex is a database backed academic application for recording home measurements, monitoring patient health trends and coordinating clinical follow-up. It integrates a React frontend, FastAPI backend and PostgreSQL database with separate patient and clinician portals.

**Live application:** https://vitanex-h2ze.onrender.com

Academic demonstration using synthetic data only; not intended for clinical use. The hosted application may take time to start. Use the approved demonstration credentials supplied with the final project page; do not use real patient information.

## User guides and demo access

| Role | Demo email | Guide |
| --- | --- | --- |
| Patient | amy.powell@vitanex.example | [Illustrated patient guide](docs/patient_guide.pdf) |
| Clinician | vincent.jones@vitanex.example | [Illustrated clinician guide](docs/clinician_user_guide.pdf) |

## Application functionality

| Patient portal | Clinician portal |
| --- | --- |
| Home dashboard and vital trends | Clinical overview and priority alerts |
| Manual and simulated device measurements | Assigned patient search and detailed records |
| Measurement history and Wellness (steps and sleep) | Vital trends, device history and monitoring adherence |
| Monitoring plan and device status | Monitoring plan, schedule and clinical alert rule management |
| Follow-up tasks and notifications | Alert evidence, lifecycle, reviews and clinical notes |
| Profile and permitted contact updates | Follow-up assignment, editing, completion and cancellation |

Patients access their own records; clinicians access assigned patients. Authentication, authorization and database row-level security enforce role-specific access. Both portals support notifications.

## Architecture and technology

```text
Patient / Clinician browser
          |
     React + Vite
          |
     FastAPI REST API (JWT authentication, Pydantic validation)
          |
     PostgreSQL (constraints, indexes, roles, RLS)
          |
     Clinical and monitoring workers / scoped synthetic simulation
```

- Frontend: React, Vite, React Router, Recharts and Lucide icons.
- Backend: Python, FastAPI, psycopg, Pydantic, JWT and Argon2 password hashing.
- Database: PostgreSQL 14.8 in local development; Neon PostgreSQL 18.7 used in hosted performance validation.
- Deployment: Render application and Neon database; GitHub Actions scheduled simulation infrastructure.
- Testing: pytest, PostgreSQL SQL suites, Node test runner and Playwright.


## Database and reproducible data

The documented baseline contains 22 core public tables, 3,652,304 records, 1,175,055 vital readings, 1,236,900 scheduled occurrences, 3,000 patients and 60 clinicians. The optimized local database occupied 745,218,851 bytes. These are benchmark snapshot counts, not live totals; corrected clinical seed counts depend on qualifying evidence.

The [final schema](database/setup_database.sql) and [ER diagram](docs/vitanex_erd.mmd) describe the relational model. Synthetic data is generated using Python and loaded in foreign-key order using PostgreSQL COPY. The [synthetic data guide](docs/phase2_synthetic_data_guide.md) and [loading metrics](docs/data_loading_metrics.md) document sources, distributions, table counts, storage and loading times.

## Local setup

### 1. Prerequisites

Install Git, Docker Desktop, Python 3.12 and Node.js compatible with Vite 8 (Node 22.12+ on the Node 22 release line). Start Docker and verify `docker ps` succeeds.

```bash
git clone https://github.com/vandanavasu92-sketch/VitaNex.git
cd VitaNex
python -m venv .venv
```

Activate the environment: macOS/Linux `source .venv/bin/activate`; Windows PowerShell `.venv\Scripts\Activate.ps1`.

```bash
python -m pip install -r requirements.txt
python -m pip install -r requirements-test.txt
npm --prefix frontend ci
```

### 2. Start PostgreSQL

Use a local PostgreSQL Docker container. For a new container, choose a private local password to replace `CHOOSE_LOCAL_PASSWORD` in the following command. Do not commit it.

```bash
docker volume create vitanex_pgdata
docker run -d --name vitanex_postgres -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=CHOOSE_LOCAL_PASSWORD -p 5401:5432 -v vitanex_pgdata:/var/lib/postgresql/data postgres:14.8
docker exec vitanex_postgres pg_isready -U postgres
```

If using an existing container, substitute its name and host port throughout the instructions. Do not remove existing volumes or databases.

### 3. Generate and load the database

```bash
python setup_demo_database.py --container vitanex_postgres --database vitanex_phase2_demo
```

The loader generates core and monitoring CSVs, creates a fresh database, installs the schema, indexes, constraints and security policies, loads the data, seeds clinical workflows and runs validation. It refuses an existing database name. Use a new name for another load; never run against production.

### 4. Configure database access and authentication

Copy `.env.example` to `.env` (macOS/Linux: `cp .env.example .env`; PowerShell: `Copy-Item .env.example .env`). Do not overwrite an existing configuration. Set `DB_HOST=localhost`, `DB_PORT=5401`, `DB_NAME=vitanex_phase2_demo`, `DB_CONTAINER=vitanex_postgres` and `DB_API_USER=vitanex_api` for the example setup.

The schema creates the restricted API role and grants the auth, patient and clinician roles. Set its password interactively:

```bash
docker exec -it vitanex_postgres psql -U postgres -d vitanex_phase2_demo
```

At the psql prompt:

```sql
\password vitanex_api
\q
```

Set `DB_API_PASSWORD` in `.env` to that password. Generate a private JWT secret with `python -c "import secrets; print(secrets.token_hex(32))"` and set `JWT_SECRET_KEY`. Configure a separate worker login using the [clinical runbook](docs/clinical_runbook.md) if running background processing; never grant the service role to the API login. Keep local demo reset and email-change switches disabled on public deployments.

### 5. Enable local demo accounts

```bash
python scripts/setup_clinical_demo_accounts.py --container vitanex_postgres --database vitanex_phase2_demo
```

Enter and confirm a temporary password when prompted. Use the patient and clinician email addresses returned by the script and the chosen password. Local synthetic accounts may differ from hosted demo accounts.

### 6. Run the application

In separate terminals at the repository root (activate the Python environment for the API):

```bash
python -m uvicorn backend.main:app --reload --port 8000
```

```bash
npm --prefix frontend run dev
```

Open http://localhost:5173. API documentation is available at http://127.0.0.1:8000/docs. The frontend development proxy forwards `/api` to port 8000.

For a production frontend build, run `npm --prefix frontend run build`. For background processing, configure the separate worker login and follow the [clinical runbook](docs/clinical_runbook.md) and [simulation guide](docs/incremental_simulation.md). `python -m backend.services.run_workers` runs one cycle, not a scheduler.

## Repository organization

| Path | Purpose |
| --- | --- |
| `backend/` | Authentication, patient and clinician APIs, monitoring and background services |
| `frontend/` | Patient and clinician React portals |
| `database/schema/` | Core, vital, monitoring and clinical table definitions |
| `database/indexes/` | Query indexes |
| `database/constraints/` | Integrity functions and triggers |
| `database/security/` | Database roles, grants and row-level security |
| `data/generators/` | Reproducible synthetic data generation |
| `data/loaders/` | Data loading scripts |
| `tests/` | Database, backend, data and frontend tests |
| `docs/` | User guides and technical documentation |
| `.github/workflows/` | Automation workflows |

## Testing

Use isolated local databases for tests that modify data or send invalid requests. See the [integration testing guide](tests/INTEGRATION_README.md) for database fixtures and integration procedures.

```bash
python -m pytest tests/backend tests/data --ignore=tests/backend/test_monitoring_expiry_workers.py -q
node --test tests/frontend/*.test.mjs
npm --prefix frontend run build
```

The standalone monitoring expiry worker script requires separate isolated verification. Do not run mutation tests or seed scripts against hosted demo data. Keep `.env`, database dumps, generated CSVs, virtual environments and dependencies out of public submissions.

## Technical documentation

| Resource | Coverage |
| --- | --- |
| [Patient portal verification](docs/patient_portal_verification.md) and [integration](docs/patient_portal_integration.md) | Patient workflows and integration |
| [Monitoring implementation](docs/monitoring_implementation.md) and [API reference](docs/monitoring_api_reference.md) | Devices, readings, schedules and adherence |
| [Clinical instructions](docs/clinical_guide.md), [runbook](docs/clinical_runbook.md) and [integration](docs/clinical_integration_notes.md) | Alerts, reviews, notes, follow-ups, notifications and worker setup |
| [Performance report](docs/phase7_performance_report.md) | Application queries, scale experiments, execution plans, timings and optimization trade-offs |
| [Incremental simulation](docs/incremental_simulation.md) | Scoped simulation, storage safeguards and execution controls |
| [Patient portal review](docs/patient_portal_review.md) | Data-quality findings and historical synthetic alert remediation limitations |

The performance report documents 17 of 23 local queries improving and eight selected Neon queries improving after targeted indexing and occurrence RLS optimization. Historical synthetic alerts may lack qualifying evidence despite the corrected generator. External email/SMS delivery is not implemented. Scheduled production activation and hosted worker operation require deployment verification.
