# Clinical workflow integration and verification

## What was integrated

The clinical workflow API is registered in `backend/main.py`. The alert evaluator, notification jobs, schemas, React components, demo-data SQL, tests, and clinician guide are placed in the existing project directories. The alert evaluator uses an in-memory cursor to process readings in batches. It does not require a `clinical_worker_state` database table or create a repository-local state folder or checkpoint file.

## 1. Install dependencies

Use the existing virtual environment and project requirements. Do not replace the team's `.env`. Before running any tests or workers, confirm the effective connection targets a disposable local database, not Neon or shared demo data.

```bash
python -m pip install -r requirements.txt
python -m compileall -q backend tests
python -m pip install -r requirements-test.txt
python -m pytest tests/backend tests/data --ignore=tests/backend/test_monitoring_expiry_workers.py -q
```

The standalone monitoring-expiry worker script is excluded from this pytest command; it requires its own isolated local database and interactive verification. See the integration guide for separate suites.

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

For a complete reproducible synthetic load, follow [the synthetic data guide](phase2_synthetic_data_guide.md).

## 7. Frontend integration

The clinician portal and patient follow-up pages are integrated
through frontend/App.jsx.

Use the existing team environment and API proxy configuration.

From the repository root, run `npm --prefix frontend ci`, `npm --prefix frontend run build` and `npm --prefix frontend run dev` with the API running on port 8000. The Vite development proxy forwards `/api` to that port.

## December 3, 2026 integration checkpoint

The isolated full integration run reported Phase 4: 7/7, Phase 5: 8/8 and notification security: 1/1. See [integration guide](../tests/INTEGRATION_README.md) for setup, evidence and limitations. The earlier SQL and clinical schema results above are historical, not reruns from this checkpoint. This historical checkpoint predates the final frontend and performance integration.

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

### Final integration and release checkpoint — December 9, 2026

- The integrated December 7 regression results are recorded in [the integration guide](../tests/INTEGRATION_README.md), including 108 successful browser cases across full and targeted runs, ten intentional skips, and no complete rerun after assertion corrections.
- Patient record layout and chart gap changes were merged in PR #27 (`222fcfb`, implementation `3ed99f2`). The record has four independently expandable sections; obsolete placeholder panels were removed. Lines are interrupted for consecutive plotted measurements more than seven days apart, without altering stored readings or counts.
- The Clinical Overview previews at most two priority alerts; the full queue remains available through View alerts. The supplied screenshots confirm the compact dashboard and patient record layouts.
- The [clinical guide](clinical_guide.md) and [one-page illustrated guide](clinician_user_guide.pdf) are included in documentation commit `6f4eb45`.
- These UI changes do not require a schema migration or data reload.

## December 9, 2026 — clinical QA results

The clinician tester reported successful manual checks in all eight assigned categories. The automated results below are from the supplied local terminal output. The exact tested Git revision, manual test record IDs, and isolation of the manual mutation/negative tests were not recorded; do not interpret this checkpoint as proof that production data remained unchanged.

| Clinical verification category | Result |
|---|---|
| Alert lifecycle, history and persistence | PASS (manual report) |
| Clinical review and note creation | PASS (manual report) |
| Follow-up assignment, editing, completion and cancellation | PASS (manual report) |
| Monitoring plan and schedule creation and editing | PASS (manual report) |
| Invalid input and device compatibility | PASS (manual report) |
| Notification filters and mark as read | PASS (manual report) |
| Role-based access and unauthorized patient access | PASS (manual report) |
| Existing functionality regression | PASS (automated suite below) |

No functional bugs were reported in these checks. Individual negative-request responses and database persistence evidence were not supplied for every category.

### Local automated regression

```bash
python -m pytest tests/backend tests/data \
  --ignore=tests/backend/test_monitoring_expiry_workers.py -q \
  && node --test tests/frontend/wellness.test.mjs \
  && npm --prefix frontend run build \
  && git --no-pager diff --cached --check
```

| Verification | Observed result |
|---|---|
| Backend and data tests | 243 passed; 264 subtests passed; 3.30 s |
| Wellness frontend tests | 11 passed; 0 failed or skipped |
| Vite production build | Passed; 2,870 modules; 1.28 s |
| Staged diff whitespace check | No errors reported |

The standalone monitoring expiry worker script was excluded and was not verified by this run. The build emitted a non-blocking chunk-size warning (924.34 kB JavaScript bundle, 261.91 kB gzip); code splitting remains an optimization opportunity. These counts supersede the earlier automated checkpoint for the scope of this command only; historical SQL and browser results remain separate.

### Release verification remaining

- Record the tested commit and confirm the environment used for manual mutation and invalid-request tests with the tester. Use an isolated synthetic database for any further such tests.
- After the teammate's consolidated fixes are deployed, verify the deployed revision and rerun affected regression checks against the final code; confirm both demo logins and read-only hosted workflows.
- Confirm hosted worker scheduling and execution with the deployment owner. Do not infer worker operation from the passing suite.
- If a defect is found, record revision, environment, reproduction steps, expected behavior, actual behavior and sanitized evidence.

## Automatic evaluation of patient API submissions

The patient-reading evaluator handles newly committed valid readings of vital types 1–7 submitted as MANUAL or DEVICE. Apply **database/migrations/patient_reading_evaluation.sql** once as the schema/table owner before enabling the API setting. The migration starts with an empty queue, runs transactionally, and is part of fresh setup. Trigger and policy DDL acquire locks on existing tables. Apply it during a quiet period with a short deployment lock timeout. The trigger enqueues only under the authenticated patient role and in the same transaction as the reading, BP details, and context. Existing readings, simulator jobs, and Steps/Sleep are outside this queue.

Provision a dedicated **vitanex_reading_evaluator_login** as LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS. Grant only **vitanex_reading_evaluator** with INHERIT FALSE, SET TRUE, ADMIN FALSE and grant database connectivity. Use the approved credential provisioning path and keep the password out of command arguments, history, logs, and source control. Keep the existing API login and evaluator credentials separate. The migration grants the evaluator only scoped SELECT and function execution. Its claim restricts rule history to the target reading’s patient and vital type. Clinical writes run through owner-owned SECURITY DEFINER functions with fixed search paths and revoked PUBLIC execute.

Configure the API environment with **READING_EVALUATION_ENABLED=true** and secret **READING_EVALUATION_DB_PASSWORD**. The evaluator uses the API's configured host, port, and database. Non-loopback connections require verify-full, channel binding, and an active libpq TLS session. **READING_EVALUATION_SSL_ROOT_CERT** can point to a trusted CA file if the system bundle is unsuitable. With the flag off, a deployed migration still saves jobs for new submissions and the API does not process them. To pause evaluation, disable the flag and restart the API. Pending jobs and clinical history are retained.

After a reading commits, the API attempts that exact job and returns **evaluation_status** as **completed** or **pending** when enabled. Completed includes a valid no-match evaluation. New evidence, open-episode refresh, dispatch of only the newly inserted inbox notifications, and job completion commit together. A qualifying repeat preserves the original trigger timestamp and clinical status. An earlier recorded reading can add evidence without moving the latest trigger backward. A failure rolls back the clinical side effects and leaves the submitted reading intact.

The API lifespan checks up to 10 ready jobs every 15 seconds while awake. Row locks and transaction-bound claims prevent duplicate processing across requests or API instances. Recoverable failures use exponential backoff capped at 15 minutes. A lost connection rolls back the claim. Free web service sleep pauses retries until the API wakes again. Check pending counts, oldest pending age, and retry attempts via the authorized operator after rollout. Keep this configuration separate from the scheduled simulator.

~~~sql
BEGIN READ ONLY;
SELECT count(*) FILTER (WHERE completed_at IS NULL) AS pending,
       min(ready_at) FILTER (WHERE completed_at IS NULL) AS next_ready_at,
       max(attempts) FILTER (WHERE completed_at IS NULL) AS highest_pending_attempts
FROM reading_evaluation.job;
ROLLBACK;
~~~
