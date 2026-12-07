# Clinical workflow integration and verification

## What was integrated

The clinical workflow API is registered in `backend/main.py`. The alert evaluator, notification jobs, schemas, React components, demo-data SQL, tests, and clinician guide are placed in the existing project directories. The alert evaluator uses an in-memory cursor to process readings in batches. It does not require a `clinical_worker_state` database table or create a repository-local state folder or checkpoint file.

## 1. Install dependencies

Use the existing virtual environment and project requirements. Do not replace the team's `.env`.

```bash
python -m pip install -r requirements.txt
python -m compileall -q backend tests
python -m unittest discover -s tests/backend -v
```

## 2. Apply the database schema

For a fresh database, run the repository's normal `database/setup_database.sql`. For an existing database, verify that the clinical tables, indexes, and approved security permissions are already present before running the workers. Do not apply schema or permission changes to a populated database without approval from the database owner.

The alert evaluator currently processes readings in batches using an in-memory cursor. It starts from the beginning on each worker run, so repeated runs may revisit earlier readings. Existing uniqueness constraints and idempotent writes prevent duplicate alert evidence and notifications, but this approach may be less efficient on large datasets.

The worker login must be a member of `vitanex_service`. The service role also needs least-privilege SELECT access to upstream patient, monitoring-plan, schedule, reading, BP-detail, and reading-context tables used by the evaluator. Have the database owner approve those grants; this integration does not broaden another team's access grants.



## 3. Run database verification

Run the full integration test first, followed by the clinical
workflow test. Use a separate fresh database for each test suite,
initialized using `database/setup_database.sql`.

The full integration test rolls back its fixture records, but
PostgreSQL sequence increments are not reversed by transaction
rollback. The clinical workflow test relies on fixed fixture IDs
and does not reset identity sequences.

Do not run either test against a database containing project
or demo data.

```bash
psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex_regression_test -f tests/database/phase2_full_integration_test.sql

psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex_clinical_test -f tests/database/test_clinical_workflows.sql
```

### Verified Regression Results

| Test suite | Passed | Failed |
|---|---:|---:|
| Full database integration | 62 | 0 |
| Clinical workflow verification | 64 | 0 |
| Python clinical schema tests | 5 | 0 |

All three test suites completed successfully in the local
verification environment.

## 4. Start and verify the API

```bash
uvicorn backend.main:app --reload
```

Open `http://127.0.0.1:8000/docs` and verify the Clinical Workflows routes. Use clinician and patient JWTs to test their respective endpoints.

## 5. Run one worker cycle

After the database owner provisions the worker login, configure these environment variables in the local environment:

- `DB_HOST`
- `DB_PORT`
- `DB_NAME`
- `DB_WORKER_USER`
- `DB_WORKER_PASSWORD`

The worker login must be a member of `vitanex_service`, which has the required least-privilege permissions. Do not commit database credentials or replace the team's `.env` file.

### Provision the local worker login (once per PostgreSQL server)

As the database administrator, check whether the intended login already exists. If absent, create a dedicated login using your own strong local password (replace the placeholder before execution):

```sql
CREATE ROLE vitanex_worker WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '<CHOOSE_LOCAL_WORKER_PASSWORD>';
GRANT vitanex_service TO vitanex_worker;
```

Do not recreate an existing login or reset another member's password. The login name is a team convention; `vitanex_service` is the required permission role. PostgreSQL roles are shared across databases on the same server. Verify login and role membership, and database CONNECT permission. The worker connection explicitly uses `SET LOCAL ROLE vitanex_service`.

Add `DB_WORKER_USER=vitanex_worker` and the matching `DB_WORKER_PASSWORD` to your local `.env` (see root `.env.example`). Do not commit the actual `.env`. The API login remains separate. Restore `DB_NAME` to the intended local development database after integration testing. Check the actual target before running any worker; worker cycles may commit writes.

Run one worker cycle:

```bash
python -m backend.services.run_workers
```

## 6. Demo data

Only run `data/generators/clinical_demo_data.sql` against a disposable database after the upstream patient, plan, schedule, and valid-reading data are loaded. The script has target-count checks and rolls back if prerequisites are not met. Do not remove those checks to force a successful load.

```bash
python - <<'PY'
from pathlib import Path

text = Path("docs/clinical_runbook.md").read_text()
fences = [line for line in text.splitlines() if line.strip().startswith("```")]

print("Code fence count:", len(fences))
print("Balanced:", len(fences) % 2 == 0)
print("Worker command present:", "python -m backend.services.run_workers\n```" in text)
PY
```

## 7. Frontend integration

The clinician portal and patient follow-up pages are integrated
through frontend/App.jsx.

Use the existing team environment and API proxy configuration.

Build from the frontend directory using npm run build.

## December 3, 2026 integration checkpoint

The isolated full integration run reported Phase 4: 7/7, Phase 5: 8/8 and notification security: 1/1. See [integration guide](../tests/INTEGRATION_README.md) for setup, evidence and limitations. The earlier SQL and clinical schema results above are historical, not reruns from this checkpoint. The frontend, performance and deployment completion criteria below remain separate.

## Completion criteria

The contribution is verified only after Python tests pass, both database suites pass, API routes work with both roles, one worker cycle succeeds, demo SQL completes on a disposable database, and both screens build and work in the existing frontend.


## December 7, 2026 clinical portal checkpoint

Branch: feature/clinical-portal

| Verification | Result |
|---|---|
| Python compilation | Passed |
| Automated tests | 54 passed |
| Subtests | 31 passed |
| Targeted API regression | 14/14 passed |
| Frontend production build | Passed |
| Clinician pages | Browser functionality confirmed |
| Clinical workflow persistence | Verified |
| Follow-up completion and cancellation | Database verified |
| Notification read status | Database verified |
| Unauthorized records | Unchanged |

The previous database integration results are historical.
They were not rerun during this checkpoint.

### Outstanding verification

- Final cancellation and notification HTTP test summary not captured.
- Combined team integration regression remains pending.
- Additional historical, empty-state and role-specific coverage pending.
- Production deployment and external notification delivery not verified.
- Frontend bundle size warning remains non-blocking.
- Illustrated clinician guide remains pending.

All mutation tests must use isolated synthetic databases.
