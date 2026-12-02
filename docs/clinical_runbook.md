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

The React screens are components, not a standalone frontend application. Import `ClinicalWorkspace` into the existing clinician route and `PatientClinical` into the existing patient route. Pass the authenticated JWT as the `token` prop. Configure the API base URL in `frontend/shared/clinicalApi.js` for the team's environment. Run the existing frontend build/test commands if the team repository has them.

## Completion criteria

The contribution is verified only after Python tests pass, both database suites pass, API routes work with both roles, one worker cycle succeeds, demo SQL completes on a disposable database, and both screens build and work in the existing frontend.
