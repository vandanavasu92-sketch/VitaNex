# VitaNex — Remote Patient Monitoring and Clinical Data Platform

**Team Cognix 3.0**

VitaNex is a synthetic academic demonstration of remote patient monitoring. It brings home measurements, monitoring adherence, alert evidence and clinical follow-up into separate patient and clinician portals. Its measurement limits support the application's data contract and have no clinical validation. Use synthetic data only.

- [Live application](https://vitanex-h2ze.onrender.com)
- Live backend at `https://vitanex-api.onrender.com` with [API docs](https://vitanex-api.onrender.com/docs) and a [health check](https://vitanex-api.onrender.com/health)
- [Patient guide](docs/patient_guide.pdf) and [clinician guide](docs/clinician_user_guide.pdf)

Use demonstration credentials from the approved distribution channel. The hosted application may take time to start.

## What VitaNex supports

| Patient portal | Clinician portal |
| --- | --- |
| Dashboard, reading entry and trends, measurement history, and Wellness | Workload overview, priority alerts, assigned-patient search and records |
| Monitoring plan, scheduled measurements and read-only device history | Vital trends, device history, adherence, plan and schedule configuration |
| Follow-ups, inbox notifications and permitted profile updates | Clinical alert rules, status transitions, evidence, reviews, notes and follow-ups |

Newly registered patients can submit manual readings. Simulated device submissions require an existing compatible device registered to the patient. The patient portal has no device registration or assignment workflow and the demo uses simulated devices.

### Nine vital measurements

Bounds are inclusive. Clinical thresholds configured by clinicians serve a separate purpose.

| Vital | Supported input |
| --- | --- |
| Blood Pressure | 40–300 mmHg systolic and 20–200 mmHg diastolic, both integers, with systolic greater than diastolic |
| Heart Rate | 20–300 bpm |
| SpO₂ | 1–100% |
| Blood Glucose | 10–1000 mg/dL or one HI/LO indicator |
| Body Temperature | 25–45 °C |
| Body Weight | 1–500 kg |
| Respiratory Rate | 1–100 breaths/min |
| Steps | 0–100,000 integer steps/day, with a finite UTC activity date through today |
| Sleep | 1–1,440 elapsed minutes/session, with ordered timezone-aware timestamps and no future time |

Add Reading displays ranges, reports field errors and rechecks the payload before submission. FastAPI independently validates the request and PostgreSQL checks stored values and structured details. Numeric scalars support up to two decimal places at ingestion. See [measurement validation and production verification](docs/patient_portal_verification.md#measurement-validation-release--december-11-2026) and the [API contract](docs/monitoring_api_reference.md#post-patientsmevitals).

## Architecture and security

- **Frontend:** React, Vite, React Router, Recharts and Lucide. Render hosts the static frontend and FastAPI backend. The frontend uses the same-origin `/api` route. Vite proxies it to the loopback backend during development.
- **Backend:** FastAPI, Pydantic, psycopg, JWT authentication and Argon2 password hashing. The API derives patient and clinician identities from the authenticated session. PostgreSQL role grants and row-level security restrict patients to their own records and clinicians to authorized assigned-patient data.
- **Patient reading evaluation:** Eligible clinical submissions enqueue a durable job with the reading. After commit, the API reuses its database connection in a separate transaction and explicitly assumes a scoped SET-only evaluator role. It evaluates rules, creates or refreshes an alert, preserves clinical status and the first trigger time, and deduplicates evidence and inbox notifications. Failed evaluations leave the reading saved and the job retryable.
- **Database and simulation:** Neon PostgreSQL 18.7 hosts `public`, `simulation` and `reading_evaluation`. The [complete ERD](docs/erd/vitanex_erd.svg) describes all 27 tables. The [simulation runbook](docs/incremental_simulation.md) covers approved synthetic scope, execution controls, storage checks, the GitHub Actions schedule and manual supervision. The historical maintenance worker is separate from patient reading evaluation.

The **December 11, 2026, 22:27 UTC production snapshot** contained **1,180,377 readings, 27 tables and 60 indexes**. See the [dated verification and per-vital counts](docs/patient_portal_verification.md#production-snapshot--december-11-2026-2227-utc). The historical benchmark database contained 22 public tables and 1,175,055 readings. The [final performance report](docs/phase7_performance_report.md) is the canonical benchmark reference. The [local dashboard API experiment](docs/query_performance_notes.md#7-final-dashboard-and-adherence-api-measurements) observed 53,911 ms before optimization and 63.85 ms afterward. Isolated SQL timings measure a separate workload. These experiments do not establish live Render latency or production concurrency guarantees.

## Entity relationship diagrams

| View | SVG | Print PDF |
| --- | --- | --- |
| Complete schema (27 tables) | [SVG](docs/erd/vitanex_erd.svg) | [A0 PDF](docs/erd/vitanex_erd.pdf) |
| Core entities | [SVG](docs/erd/core_entities.svg) | [A3 PDF](docs/erd/core_entities.pdf) |
| Vital measurements | [SVG](docs/erd/vital_measurements.svg) | [A3 PDF](docs/erd/vital_measurements.pdf) |
| Monitoring and clinical workflows | [SVG](docs/erd/monitoring_clinical_workflows.svg) | [A1 PDF](docs/erd/monitoring_clinical_workflows.pdf) |
| Simulation and reading evaluation | [SVG](docs/erd/simulation_reading_evaluation.svg) | [A3 PDF](docs/erd/simulation_reading_evaluation.pdf) |

All views derive from the [editable Mermaid source](docs/vitanex_erd.mmd). Focused views repeat relevant reference tables and show relationships within their scope.

## Reproduce locally

### 1. Install the verified toolchain

Use Git, Docker, **Python 3.11.1**, **Node.js 20.20.2**, and PostgreSQL 18.7. The language versions are recorded in [`.python-version`](.python-version) and [`frontend/.node-version`](frontend/.node-version).

```bash
git clone https://github.com/vandanavasu92-sketch/VitaNex.git
cd VitaNex
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-test.txt
npm --prefix frontend ci
(cd frontend && npx playwright install chromium)
```

On PowerShell, activate with `.venv\Scripts\Activate.ps1`. Use `requirements.txt` alone for a runtime-only Python environment. The test requirements include it. Provision Chromium for browser tests. Linux runners may also require Playwright's documented browser system dependencies.

### 2. Start a fresh local database

Choose an unused container name, **new volume** and free port. This example binds the database to loopback and mounts the PostgreSQL 18 volume at `/var/lib/postgresql`. Set `POSTGRES_PASSWORD` privately in the current shell before the Docker command and remove it from the shell after use. Preserve older databases and volumes.

```bash
docker volume create vitanex_pg18_data
docker run -d --name vitanex_pg18 -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD \
  -p 127.0.0.1:55444:5432 -v vitanex_pg18_data:/var/lib/postgresql postgres:18.7
docker exec vitanex_pg18 pg_isready -U postgres -d postgres
python setup_demo_database.py --container vitanex_pg18 --database vitanex_pg18_demo
```

Wait for database readiness before running the loader. It requires a local administrator able to create databases and roles and grant memberships. It refuses an existing database name, runs [ordered setup](database/setup_database.sql), generates and loads synthetic data, seeds clinical examples and validates the result. For schema-only setup, run `database/setup_database.sql` in an empty database with psql `ON_ERROR_STOP` and the included files available at their relative paths. See the [synthetic data guide](docs/phase2_synthetic_data_guide.md).

**Existing database upgrade.** Use a verified recovery point and the applicable additive migrations, in setup order, as the authorized schema owner and role grantor. Establish which migrations are already installed. The evaluator schema must precede the SET-only membership migration. Audit for compatibility before applying `vital_measurement_validation.sql`, preserve its `NOT VALID` checks and verify the resulting catalog. See the [clinical cutover runbook](docs/clinical_runbook.md#shared-api-evaluator-cutover-and-rollback) and [validation rollout notes](docs/patient_portal_verification.md#measurement-validation-release--december-11-2026). Existing deployments use this upgrade path in place of the fresh loader and seed.

### 3. Configure and start the app

Copy [`.env.example`](.env.example) to an untracked `.env` if one does not exist. For this example use `DB_HOST=127.0.0.1`, `DB_PORT=55444`, `DB_NAME=vitanex_pg18_demo`, `DB_CONTAINER=vitanex_pg18` and `DB_API_USER=vitanex_api`. Set the API role password on the **local** database using an interactive administrator psql session and `\password vitanex_api`, then set `DB_API_PASSWORD` to the same value. Generate and set a private `JWT_SECRET_KEY`. Preserve existing authentication settings and keep demo reset and email-change options disabled outside disposable fixtures.

The API login needs the authentication, patient and clinician role memberships. Leave `READING_EVALUATION_ENABLED=false` until the evaluator migrations and the SET-only membership have been verified. Then opt in locally with `READING_EVALUATION_ENABLED=true` if testing automatic alert evaluation. This path uses the API login and requires no separate evaluator password. Leave worker credentials unset unless running the approved [local maintenance worker](docs/clinical_runbook.md#5-run-one-local-maintenance-worker-cycle).

```bash
python scripts/setup_clinical_demo_accounts.py --container vitanex_pg18 --database vitanex_pg18_demo
```

The script prompts for a temporary local password and prints the synthetic sign-in email addresses. Run the backend and frontend in separate terminals:

```bash
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
npm --prefix frontend run dev
```

Open `http://localhost:5173`. The local API reference is at `http://127.0.0.1:8000/docs`.

## Verification and limitations

Use the [integration testing guide](tests/INTEGRATION_README.md#final-measurement-validation-regression--december-11-2026) for the final backend, browser, database, evaluator and build commands. Use isolated local fixtures for tests that write data. The final local release verification passed 236 backend tests, 1,007 subtests, 18 frontend tests, 62 database integrity checks and the production build. One standalone helper was deselected. All nine vitals passed manual UI validation.

Delivery is limited to in-app notifications. Free hosting may pause the API retry loop while the service sleeps. Historical seeded alert correction is deferred because complete rule revision history is unavailable. Longitudinal safety and physical device integration are outside this synthetic academic project.

Further reading: [monitoring implementation](docs/monitoring_implementation.md), [clinical workflows](docs/clinical_runbook.md), [patient portal review](docs/patient_portal_review.md), [loading and storage metrics](docs/data_loading_metrics.md), and the [final performance report](docs/phase7_performance_report.md).
