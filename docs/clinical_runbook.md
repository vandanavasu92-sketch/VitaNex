# Clinical workflow integration and verification

## What was integrated

The clinical workflow API is registered in `backend/main.py`. The alert evaluator, notification jobs, schemas, React components, demo-data SQL, tests, and clinician guide are placed in the existing project directories. The legacy maintenance worker uses an in-memory cursor to process reading history in batches. The maintenance worker has no durable reading checkpoint. Automatic patient reading evaluation uses the durable queue described below.

## 1. Install dependencies

Use the verified toolchain and test requirements from the [local setup guide](../README.md#reproduce-locally). Do not replace the team's `.env`. Before running any tests or workers, confirm the effective connection targets a disposable local database, not Neon or shared demo data.

```bash
python -m pip install -r requirements-test.txt
python -m compileall -q backend tests
python -m pytest tests/backend tests/data --ignore=tests/backend/test_monitoring_expiry_workers.py -q
```

The standalone monitoring-expiry worker script is excluded from this pytest command; it requires its own isolated local database and interactive verification. See the integration guide for separate suites.

## 2. Apply the database schema

For a fresh PostgreSQL 18.7 database, run `database/setup_database.sql` with psql `ON_ERROR_STOP` and the included files available at their relative paths. For an existing database, verify that the clinical tables, indexes, and approved security permissions are already present before running the workers. Do not apply schema or permission changes to a populated database without approval from the database owner.

The local maintenance worker processes reading history in batches using an in-memory cursor. It starts from the beginning on each worker run, so repeated runs may revisit earlier readings. Existing uniqueness constraints and idempotent writes prevent duplicate alert evidence and notifications, but this approach may be less efficient on large datasets.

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

## 5. Run one local maintenance worker cycle

Use the maintenance worker on a disposable local fixture. The cycle scans eligible reading history from ID zero and can write alerts, notifications and occurrences. Automatic patient reading evaluation uses the separately scoped API path described below. After the database owner provisions the local worker login, configure:

- `DB_HOST`
- `DB_PORT`
- `DB_NAME`
- `DB_WORKER_USER`
- `DB_WORKER_PASSWORD`

The worker login must be a member of `vitanex_service`, which is a separate NOLOGIN group with BYPASSRLS and limited table grants. Do not commit database credentials or replace the team's `.env` file.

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

### Historical release verification remaining — December 9, 2026

- Record the tested commit and confirm the environment used for manual mutation and invalid-request tests with the tester. Use an isolated synthetic database for any further such tests.
- After the teammate's consolidated fixes are deployed, verify the deployed revision and rerun affected regression checks against the final code; confirm both demo logins and read-only hosted workflows.
- Confirm hosted worker scheduling and execution with the deployment owner. Do not infer worker operation from the passing suite.
- If a defect is found, record revision, environment, reproduction steps, expected behavior, actual behavior and sanitized evidence.

## Automatic evaluation of patient API submissions

**Production status, December 11, 2026:** The shared API evaluator is active on release `71875d3`. The former `vitanex_reading_evaluator_login` has been disabled and the retired evaluator password and CA variables were removed from Render. The runtime uses the shared API transport settings. The cutover and retirement procedures below apply to approved work on another target or a separately authorized rollback. See the [measurement release verification](patient_portal_verification.md#measurement-validation-release--december-11-2026).

The patient-reading evaluator handles newly committed valid readings of vital types 1–7 submitted as MANUAL or DEVICE. Apply **database/migrations/patient_reading_evaluation.sql** once as the schema/table owner before enabling the API setting. The migration starts with an empty queue, runs transactionally, and is part of fresh setup. Trigger and policy DDL acquire locks on existing tables. Apply it during a quiet period with a short deployment lock timeout. The trigger enqueues only under the authenticated patient role and in the same transaction as the reading, BP details, and context. Existing readings, simulator jobs, and Steps/Sleep are outside this queue.

Apply **database/migrations/patient_reading_evaluation_api_role.sql** after the original evaluator migration. It grants the server-side **vitanex_api** login SET-only membership in **vitanex_reading_evaluator** with INHERIT FALSE, SET TRUE, and ADMIN FALSE. The evaluator group is NOLOGIN. Patient and clinician database roles receive no grant. PostgreSQL checks SET ROLE against the session login, so the API login and SQL execution must remain server-side. The evaluator continues to use scoped SELECT and owner-owned SECURITY DEFINER functions with fixed search paths and revoked PUBLIC execute. No direct clinical write grants are needed.

The submission handler reuses its API connection in a separate transaction after ingestion commits. The transaction-local patient role and identity have reset when evaluation starts. The retry loop also uses the existing API connection factory. Eligible rules are enabled, match the vital type and belong to an ACTIVE plan that covers the reading's recorded UTC date.

**Production transport gate.** The evaluator requires an active libpq TLS session before it claims a job on a non-loopback connection. Certificate and hostname verification and channel binding follow the shared API connection policy. The evaluator does not independently require `verify-full` or `channel_binding=require` and makes no changes to the shared connection settings. If remote TLS is inactive, the submitted reading and its pending job remain saved. Loopback fixtures may run without TLS.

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
### Shared API evaluator cutover and rollback

1. Review the pending queue and outstanding claims in a read-only transaction. Keep completed and pending jobs and agree which outstanding submissions can be processed before enabling retries. The upgrade neither creates jobs for historical readings nor changes any existing job.
2. Verify the migration operator can grant the existing evaluator group. Apply the membership migration during a quiet period, then verify SET-only membership, the absence of direct clinical writes, and the continued availability of patient and clinician roles.
3. Deploy the backend with **READING_EVALUATION_ENABLED=false**. Verify login and both dashboards with the existing API settings. Enable deliberately after the queue review and check that a new approved synthetic submission completes evaluation. If the remote session has no active TLS, evaluation leaves the job pending. The frontend and scheduled simulator require no change.
4. To roll back, disable evaluation and redeploy the backend with the flag off. Let active evaluator transactions finish, then reverse the grant with `REVOKE vitanex_reading_evaluator FROM vitanex_api;` if needed. Leave the enqueue trigger, queue, functions, clinical history, and simulation controls in place. Saved readings and pending jobs remain available.
5. After the shared connection is verified in production, retire the old login and settings separately.

### Retire the former evaluator login after cutover

Check application and operator consumers and confirm the role exists on the intended Neon branch. Run the following catalog checks using an authorized operator. The output contains counts only.

~~~sql
BEGIN READ ONLY;
WITH legacy AS (SELECT oid FROM pg_roles WHERE rolname = 'vitanex_reading_evaluator_login')
SELECT (SELECT count(*) FROM legacy) AS role_present,
       (SELECT count(*) FROM pg_stat_activity WHERE usesysid IN (SELECT oid FROM legacy)) AS sessions,
       (SELECT count(*) FROM pg_auth_members m JOIN legacy r
          ON r.oid IN (m.roleid, m.member, m.grantor)) AS memberships,
       (SELECT count(*) FROM pg_shdepend d JOIN legacy r ON d.refobjid = r.oid
          WHERE d.refclassid = 'pg_authid'::regclass) AS shared_dependencies;
ROLLBACK;
~~~

If the login has no consumers or sessions, disable `vitanex_reading_evaluator_login` with `NOLOGIN` after approval. Remove the old Render settings `READING_EVALUATION_DB_PASSWORD` and `READING_EVALUATION_SSL_ROOT_CERT`. Remove `neon-ca.pem` only after confirming that the API transport and all other consumers do not reference it. Keep `READING_EVALUATION_ENABLED` and the `vitanex_reading_evaluator` NOLOGIN group.

Before any later role removal, inventory the role's exact grants, ownership, memberships, and shared dependencies across the cluster. Revoke only the former login's identified grants and recheck that sessions, memberships and shared dependencies are zero. Confirm the Neon branch role inventory after any separately approved change. Preserve the queue and scoped functions. This cleanup does not belong in fresh database setup.
