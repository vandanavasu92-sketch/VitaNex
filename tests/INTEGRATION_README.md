# VitaNex integration testing
The integration runners are included under `tests/backend`. Use the [verified toolchain](../README.md#reproduce-locally) and look below for the historical workflow suites and the final measurement validation regression.

## Safety and setup (PowerShell)
Stop FastAPI and background workers. Use a local PostgreSQL 18.7 server and a new empty database for each current run. The December 3 sections below retain the original runtime evidence. These commands assume psql/createdb are on PATH and postgres is the admin; substitute your existing connection details as needed. Setup creates schema and grants in the new database and may reuse existing cluster roles; do not change existing role passwords or memberships without approval.

```powershell
createdb -h 127.0.0.1 -p 55444 -U postgres vitanex_integration_test_01
psql -X -h 127.0.0.1 -p 55444 -U postgres -d vitanex_integration_test_01 -v ON_ERROR_STOP=1 -f database/setup_database.sql
$env:DB_NAME = 'vitanex_integration_test_01'
python -m pip install -r requirements-test.txt
python -m compileall -q tests/backend
python tests/backend/run_full_integration.py --phase all
```
The .env still supplies DB_HOST, DB_PORT, DB_API_USER, DB_API_PASSWORD, JWT_SECRET_KEY and DB_WORKER_USER/DB_WORKER_PASSWORD for Phase 5. The process environment overrides .env. For worker tests, configure a separate existing worker login that is a member of vitanex_service; do not use postgres as the worker. Check that this login has CONNECT to the new database. TestClient runs FastAPI in process; no uvicorn required. Enter the dedicated database name and admin password when prompted. The new runner commits deterministic fixture shapes with generated IDs, stops on the first failure, and retains the database for diagnosis. Use a new empty database for subsequent runs; do not change the guard or use the demo database. `--phase 4` runs Phase 4 alone; `--phase 5` runs Phase 4 prerequisites plus Phase 5; `--phase all` adds direct notification security. Restore the previous environment variable after testing (e.g. Remove-Item Env:DB_NAME if it was not set before).

## Coverage and limitations
- Phase 4: registration and clinician assignment, login and role checks, phone update, restricted email-change rejection and rollback, new patient, monitoring and device reads, manual and device vitals, history, dashboard and negative requests, reassignment with fixture restoration.
- Phase 5: real worker login, demo password reset, normal/abnormal alert evaluation, critical escalation, recipient notifications, dispatch and read status, acknowledgement/review/note/follow-up, reminders, missed reading notifications, explicit SQL late-reading reconciliation, plan expiry and completed-plan evaluation.
- Security: restricted login with RLS, recipient isolation, status transitions, forbidden text and delete operations, rollback.
- Existing regression scripts cover additional boundary cases and run separately when needed; the full integration runner does not invoke them. The existing run_backend_regression.py explicitly requires a populated database named vitanex, and its live expiry mode needs uvicorn. Do NOT point that runner at this new fixture database or run it on production. Run existing SQL suites on separate fresh databases (see clinical_runbook.md); synthetic validation on a disposable generated dataset. New runner deliberately does not auto-run these incompatible environments.
- Not covered exhaustively: every vital subtype/context and trend-rule combination, every concurrency failure, frontend, synthetic generation, performance, real email/SMS delivery. Existing schema and clinical tests cover some of these. Confirm scope against the requirements/design document before claiming all Phase 4/5 requirements pass. No token-based password reset, device/plan creation endpoint, or automatic late-occurrence reconciliation is asserted. Expired-but-stored-ACTIVE endpoint behavior is logged for review. No code changes are made to fix findings. A failed group means subsequent groups are NOT RUN; report counts are groups, not individual scenarios.

## Docker alternative (Windows without local psql)

Use the following alternative with the new PostgreSQL 18.7 container from the README. Run from the repository root; stop on errors.

```powershell
$container = "vitanex_pg18"
$db = "vitanex_integration_test_04"
docker exec $container createdb -U postgres $db
# Stop if database creation fails; do not reuse an existing database.
docker exec $container mkdir -p /tmp/vitanex-integration-setup
docker cp database/. "${container}:/tmp/vitanex-integration-setup/"
docker exec $container psql -X -U postgres -d $db -v ON_ERROR_STOP=1 -f /tmp/vitanex-integration-setup/setup_database.sql
# Stop if initialization fails.
$previousDb = $env:DB_NAME
$env:DB_NAME = $db
try {
    python tests/backend/run_full_integration.py --phase all
} finally {
    if ($null -eq $previousDb) { Remove-Item Env:DB_NAME -ErrorAction SilentlyContinue }
    else { $env:DB_NAME = $previousDb }
}
```

## Verified run — December 3, 2026

Local PostgreSQL 14.8, port 5401, dedicated database `vitanex_integration_test_03`. Results recorded from the developer's actual terminal output, not a new execution during documentation preparation.

| Suite | Passed | Failed |
| --- | ---: | ---: |
| Phase 4 backend integration | 7 | 0 |
| Phase 5 functional integration | 8 | 0 |
| Notification database security | 1 | 0 |
| Total | 16 | 0 |

| Check | Verified workflow | Result |
| --- | --- | --- |
| P4-01 | Registration, assignment, login, validation, hash | PASS |
| P4-02 | Authentication, role isolation, clinician access | PASS |
| P4-03 | Phone update, email restriction, rollback, login | PASS |
| P4-04 | Empty dashboard and invalid parameters | PASS |
| P4-05 | Real plan, schedule, device and history integration | PASS |
| P4-06 | Manual/device reading, history, dashboard, rollback | PASS |
| P4-07 | Reassignment and RLS access changes (SQL fixture) | PASS |
| P5-01 | Worker connection and role | PASS |
| P5-02 | Demo password reset to login | PASS |
| P5-03 | Normal/abnormal readings, evaluator, alert, isolation, idempotency | PASS |
| P5-04 | Escalation, dispatch, both inboxes, read and unread count | PASS |
| P5-05 | Acknowledgement, review, note, follow-up and resolution | PASS |
| P5-06 | Reminder dispatch, duplicate prevention, follow-up completion | PASS |
| P5-07 | Missed reading, both inboxes, late reconciliation (SQL fixture) | PASS |
| P5-08 | Expiry display and completed-plan evaluator behavior | PASS |
| SEC-01 | Patient and clinician notification DB transitions, grants and rollback | PASS |

Earlier attempts exposed a test expectation incompatible with the local email-change guard (corrected in P4-03) and missing worker configuration (resolved with a dedicated login and local environment variables). No application security restrictions were weakened to pass these checks.

## Review and scope

The successful run logged `REVIEW: expired plan endpoint returns 200`. This is an open contract review, not a failure. Keep dynamic expiry display and do not introduce automatic COMPLETED updates at this checkpoint. See [clinical integration notes](../docs/clinical_integration_notes.md).

Counts are check groups, not individual assertions or exhaustive requirement coverage. Reassignment and late reconciliation used SQL fixtures. Successful email-change synchronization is not asserted by P4-03; it checks restriction and rollback. Demo password reset is local-only. Dedicated runtime verification of alerts after schedule end dates, schedule/adherence handling, every vital subtype and trend-rule combination, concurrency, query performance, frontend, public hosting and external email/SMS delivery are outside this run. Previous Phase 2/3 results are separate; rerun affected tests if implementation or schema changes. Do not repeat the successful suite solely for documentation changes.

## Final regression verification — December 7, 2026

### Consolidated testing results

| Test category | Successful checks |
|---|---:|
| Backend regression | 176/176 |
| Synthetic data validation | 11/11 |
| Wellness frontend logic | 11/11 |
| Database integration | 16/16 |
| Monitoring lifecycle integration | 7/7 |
| Browser integration | 108/108 |
| Total | 329/329 |

The total represents successful tests and integration check groups
across the recorded verification runs, rather than a single test
runner execution.

Ten browser tests were intentionally skipped according to the
applicable password-reset configuration.

The initial full browser execution produced 103 passing tests,
five failures and ten intentional skips. The five failures were
resolved by correcting outdated UI heading assertions. Targeted
reruns passed without changes to application functionality.

The complete browser suite was not rerun after these assertion
corrections. Repeated successful checks are not double-counted.

Additional verification:

- Python dependency validation: PASS.
- Python compilation: PASS.
- Frontend dependency installation: PASS.
- Frontend production build: PASS.
- Browser test database cleanup: PASS.
- Consolidated monitoring lifecycle execution: 7/7 PASS.

### Monitoring lifecycle integration runner

Permanent runner:
`tests/backend/test_monitoring_lifecycle_integration.py`

The runner verifies plan creation, schedule validation, occurrence
generation, schedule modification, overdue notifications, late
reading reconciliation, adherence consistency, access isolation
and historical preservation after plan completion.

Use a freshly initialized, empty local database with the
`vitanex_integration_test_` prefix.

Administrator and worker credentials are required. The runner
commits synthetic fixtures and retains the database for inspection.

See `docs/monitoring_implementation.md` for reproduction instructions.

### Cloud integration testing

Permanent runner:
`tests/backend/run_cloud_integration.py`

The cloud runner supports the existing database integration
scenarios against a dedicated Neon PostgreSQL test database.

Required safeguards include:

- Explicit expected Neon hostname and database name.
- Direct database endpoint rather than a pooled endpoint.
- Dedicated database prefix `vitanex_integration_test_cloud_`.
- TLS certificate and hostname verification.
- Required channel binding.
- Separate administrator, API and worker identities.
- Verification of API role restrictions and worker permissions.
- Empty integration database validation.
- Explicit database confirmation before committing fixtures.
- Disabled local password-reset and email-change demonstrations.

The expected hostname and database name are configured through
VITANEX_CLOUD_TEST_HOST and VITANEX_CLOUD_TEST_DB.

Database connection settings, credentials, JWT configuration
and TLS settings must be supplied through environment variables.

The runner supports --phase 4, --phase 5 and --phase all.

The configurable runner passed Python syntax and command-line
validation. Cloud execution after the latest runner changes
remains to be verified separately.

Never execute integration tests against the deployed application
database or a database containing real patient information.

### Verification limitations

The recorded results establish functional correctness for the
tested scenarios. Dedicated concurrent workload stress testing,
production-scale worker throughput testing and final deployed
application verification remain outside this local regression run.

## Final measurement validation regression — December 11, 2026

The release suite for `71875d3` passed **236 backend tests, 1,007 subtests, 18 frontend tests and 62 database integrity checks**. The standalone monitoring-worker helper was deselected from pytest discovery. Fresh installation, additive upgrade, rollback and the production frontend build passed. Manual UI validation covered all nine vitals. The hosted smoke check verified that the form blocked 500 bpm and accepted a simulated smartwatch reading of 78 bpm that completed evaluation. See the [dated production verification](../docs/patient_portal_verification.md#production-snapshot--december-11-2026-2227-utc).

Use Python 3.11.1, Node 20.20.2, and the [PostgreSQL 18.7 setup](../README.md#reproduce-locally). Install the pinned test requirements, run `npm --prefix frontend ci`, and install Chromium with `(cd frontend && npx playwright install chromium)`. On PowerShell, run the Node commands in the indicated directories. The variables in the command below use Bash syntax.

### Backend, browser and build

From the repository root, using the activated virtual environment:

```bash
PYTHON_DOTENV_DISABLED=1 READING_EVALUATION_ENABLED=false DB_HOST=127.0.0.1 DB_PORT=1 \
  JWT_SECRET_KEY=local-measurement-tests .venv/bin/python -m pytest tests/backend -q \
  --deselect=tests/backend/test_monitoring_expiry_workers.py::test

node --test tests/frontend/add-reading.test.mjs tests/frontend/clinical-presentation.test.mjs \
  tests/frontend/monitoring-trends.test.mjs tests/frontend/wellness.test.mjs
npm --prefix frontend run build
```

The placeholder JWT value is only for this offline test process. The unused loopback port and disabled dotenv loading isolate this command from application configuration. `tests/data` is a separate synthetic-generator suite.

### PostgreSQL checks

Use independent, empty local fixtures where a test relies on fixture IDs or sequence state. Install the final `database/setup_database.sql` on the fresh fixture as a local administrator who can create roles and make grants. Use the original schema plus previously installed migrations on a separate upgrade fixture and apply `database/migrations/vital_measurement_validation.sql` independently. Keep production credentials out of the environment.

```bash
docker exec -i "$fixture_container" psql -X -v ON_ERROR_STOP=1 -U postgres \
  -d "$measurement_fixture_database" < tests/database/test_vital_measurement_validation.sql
docker exec -i "$fixture_container" psql -X -v ON_ERROR_STOP=1 -U postgres \
  -d "$integrity_fixture_database" < tests/database/phase2_full_integration_test.sql
docker exec -i "$fixture_container" psql -X -v ON_ERROR_STOP=1 -U postgres \
  -d "$measurement_fixture_database" < database/audits/vital_measurement_compatibility.sql
```

Set the container and database variables to approved local fixtures first. The measurement regression should pass on both the fresh and upgraded schema. For rollback verification, run the measurement migration in a dedicated rollback-only transaction on the upgrade fixture and compare the prior constraint definitions and representative existing reading/job rows before and after. Then apply the approved migration normally on that fixture and verify the new catalog. Rollback checks must never run on an application database.

### Real API and evaluator integration

Use the dedicated PostgreSQL 18.7 evaluator runner on loopback. Its built-in fixture is `vitanex_notification_test_pg18` on port 55443. The built-in fresh database `vitanex_shared_api_eval_fresh` must contain the final schema and no patients, readings or jobs. The runner checks the fixture address and takes the local administrator password from that container. It uses a dedicated fixture API login and expects the SET-only role membership installed by setup.

```bash
PYTHON_DOTENV_DISABLED=1 .venv/bin/python tests/backend/run_patient_reading_evaluation_integration.py --fresh
```

The measurement release rerun pointed the same runner at its dedicated empty measurement fixture before invoking it. The test checks both Sleep timestamp overflow cases, HTTP 422 with no durable effects, 185/95 alert creation and 190/96 refresh, notification deduplication, and evaluator security and retry behavior. The runner also has a distinct existing-evaluator-schema role-upgrade mode. That mode assumes the shared API evaluator membership has not already been applied and does not replace the measurement migration upgrade check above.
