# VitaNex â€” Patient Portal Integration and Verification

**Team:** Cognix 3.0
**Verification date:** December 5, 2026
**Integration branch:** `integration/patient-portal`
**Status:** Local integration regression passed; team review and merge to `main` pending.

## 1. Purpose and scope

This document records the integration of Member 1's frontend with Member 2's available patient portal functionality, including the existing clinical workspace and patient follow-up route from Member 3. It provides a reproducible local verification procedure for teammates before merging to `main`. The results apply to the tested local code, not to a deployed system or unfinished features.

## 2. Implementation completed

| Area | Integrated functionality |
|---|---|
| Member 1 | Patient/clinician login, patient registration, local demo password recovery, patient dashboard, profile, notifications, session restoration, sign-out and role-based routing |
| Member 2 | Add Reading, Reading History, My Plan (monitoring plan and schedules), Devices (including status history) |
| Member 3 (partial) | Existing patient My Follow-ups route and clinician workspace connected; basic access verification only |
| Shared frontend | Common patient navigation, authenticated API access, consistent page proportions, typography and footer placement |
| UI corrections | Dropdown border/picker styling, chart headroom and axis-label spacing, follow-up link placement, history footer positioning |
| Backend integration | Existing FastAPI endpoints reused; device identifier and reading received timestamp exposed in integrated responses |
| Database | Existing PostgreSQL schema, integrity checks, roles and RLS retained; no new schema required by the patient UI integration |
| Test infrastructure | Existing centralized test folder extended; one runner coordinates backend, data, workers, browser automation and production build |

The integrated frontend uses real API responses rather than mock patient records for the completed workflows. The local demo recovery feature is not intended for public deployment.

## 3. Final verification results

The final local runner output on December 5, 2026 reported:

| Stage | Result | Exit code |
|---|---|---:|
| Backend + data + workers | PASS | 0 |
| UI â€” password reset enabled | PASS | 0 |
| UI â€” password reset disabled | PASS | 0 |
| Production frontend build | PASS | 0 |

| Browser mode | Passed | Failed | Intentional skips | Duration |
|---|---:|---:|---:|---:|
| Reset enabled | 57 | 0 | 2 | 5.1 min |
| Reset disabled | 51 | 0 | 8 | 4.4 min |
| Total | **108** | **0** | **10** | **9.5 min** |

There are 59 test cases per mode (118 scheduled executions). All 108 executed browser tests passed. The remaining 10 executions were intentionally skipped because the relevant password-reset mode was not enabled. The duration is the combined browser test duration, not total runner duration. Backend counts are not added to the browser total; the uploaded final log establishes the backend stage exit status but does not include its detailed beginning.

### 3.1 Regression history

The initial combined run passed backend/data/workers and build, but 12 browser cases per mode timed out at a shared measurement-dropdown locator. The script was corrected to locate the nested select using its visible field caption. No application change was required for that fix. A targeted Blood Pressure test passed, followed by all 12 previously failing cases in the reset-enabled mode. The complete final run then passed in both modes.

## 4. Test coverage

### 4.1 Patient and authentication workflows

| Screen / area | Covered checks |
|---|---|
| Registration | Valid registration, clinician assignment, account/profile persistence, Argon2 hash, duplicate email, required fields, invalid DOB/email/password/phone, duplicate submission and simulated gateway failure |
| Login / recovery | Patient and clinician login, role inheritance, password visibility, reset enabled/disabled, valid and incorrect recovery details, password hash and old/new login behavior |
| Dashboard | Empty/populated states, identity and counts, seven clinical vital trends, three time ranges, SQL/API/UI comparisons |
| Profile | Field values, cancel, phone update persistence and protected update rejection |
| Notifications | Empty/populated states, filters, pagination, mark as read, dashboard synchronization, ordering and recipient isolation |
| Session and routing | Refresh, navigation history, sign-out, protected routes, tampered/expired token, clinician session restoration, API 401 sign-out and 403 session preservation |
| Responsive layout | Covered patient pages checked for viewport overflow; not exhaustive visual comparison |
| My Follow-ups | Existing page loads a fixture and API returns the record; patient status-update attempt rejected |
| Clinician workspace | Existing login/session and role restriction smoke coverage; not full clinician UI testing |

### 4.2 Measurement submission cases

Each M2-VITAL case uses a real browser submission, verifies HTTP 201, independently queries SQL, compares the reading detail API and checks filtered Reading History and its details panel. Numeric clinical readings also check the latest-vital dashboard API; raw glucose and wellness dashboard display are not asserted by these cases.

| ID | Measurement / scenario | Final result (both modes) |
|---|---|---|
| M2-VITAL-1 | Blood pressure 123/79 mmHg | PASS |
| M2-VITAL-2 | Heart rate 83.25 | PASS |
| M2-VITAL-3 | SpO2 at 100% | PASS |
| M2-VITAL-4 | Numeric glucose 109.5 | PASS |
| M2-VITAL-5 | Glucose HI (raw) | PASS |
| M2-VITAL-6 | Glucose LO (raw) | PASS |
| M2-VITAL-7 | Temperature 36.65 | PASS |
| M2-VITAL-8 | Weight 71.5 | PASS |
| M2-VITAL-9 | Respiratory rate 17 | PASS |
| M2-VITAL-10 | Steps 4321, COMPLETE | PASS |
| M2-VITAL-11 | Sleep duration 420 minutes | PASS |

Additional cases:

- `M2-PORTAL-01`: empty history, devices and missing monitoring plan.
- `M2-PORTAL-02`: active and expired plan, schedules, device identifier, battery level, status events, history and device pagination (50 + 3 fixture rows), SQL/API ordering.
- `M2-PORTAL-03`: device reading submission, manual BP posture context, invalid BP relationship without database write, foreign device/read isolation, unauthenticated endpoints, invalid SpO2 and pagination parameters.
- `M3-SMOKE-01`: existing patient follow-up page and read-only access.

### 4.3 Backend, database and workers

The runner invokes the following existing backend unit suites and the disposable integration coordinator:

- `test_patient_api_auth.py`, `test_patient_device_access.py`, `test_patient_monitoring_access.py`, `test_vital_schemas.py`, `test_clinical_schemas.py`.
- `tests/database/phase2_full_integration_test.sql` (constraints and RLS).
- `phase4_full_integration_test.py`, `phase5_full_integration_test.py`, `test_notification_security.py` (existing access, clinical workflow, worker and notification checks).

The synthetic-data audit checks the presence of 22 expected tables, reports row counts and table/index storage, requires at least one million primary vital readings and all nine measurement categories, and checks structured reading details, timestamp ordering, device ownership, alert evidence quality, no wellness clinical alerts, exclusive notification recipients and valid matched readings in scheduled occurrences. The audit checks the loaded data; it does not regenerate the dataset or establish that every possible data invariant holds.

### 4.4 Expected rejection responses

HTTP 401, 403, 404 and 422 responses are expected in designated negative scenarios: unauthenticated/wrong-role access, protected profile changes, foreign patient records or devices, missing plan and invalid inputs. These responses are assertions of the application contract, not failures when the test expects them.

## 5. Repository files and prerequisites

| File | Purpose |
|---|---|
| `tests/frontend/run_auth_ui.py` | Main integration entry point |
| `tests/frontend/auth-modals.spec.mjs` | Playwright browser workflows and assertions |
| `tests/frontend/auth_ui_db.py` | Disposable database fixtures and independent SQL checks |
| `tests/frontend/playwright.config.mjs` | Chromium, sequential worker, reports and screenshots |
| `tests/frontend/vite.e2e.config.mjs` | Isolated test frontend/API configuration |
| `tests/backend/run_disposable_integration.py` | Internal backend/data/worker coordinator; do not run directly on source database |

Use an initialized **local synthetic** PostgreSQL database named `vitanex`, with the shared schema, synthetic data, database roles and working API/worker credentials. See the existing root `README.md`, `tests/INTEGRATION_README.md` and `.env.example` for initialization. Git does not contain the running local database or its Docker volume. A fresh empty schema is insufficient for the complete dataset audit.

Install dependencies if not already installed (PowerShell, repository root):

```powershell
python -m pip install -r requirements.txt -r requirements-test.txt
cd frontend
npm.cmd ci
npx.cmd playwright install chromium
cd ..
```

Use `npm.cmd install` if the checkout does not have a lockfile. Use the appropriate local Python environment. These installation commands are setup guidance, not a separate installation verification performed during this run.

Configure root `.env` privately using `.env.example` (do not overwrite an existing working configuration). Required settings include `DB_HOST` (localhost/127.0.0.1/::1), `DB_NAME=vitanex`, `DB_PORT` (5401 in the original Docker setup), `DB_API_USER`, `DB_API_PASSWORD`, `DB_WORKER_USER`, `DB_WORKER_PASSWORD`, and `JWT_SECRET_KEY`. `DB_ADMIN_USER` defaults to `postgres`. Keep demo flags disabled for normal use. The runner sets reset mode for its child processes and disables demo email changes. Never commit real credentials.

## 6. How to reproduce the results

### 6.1 Check out the integration branch (after it has been pushed)

Start from a clean working tree; commit or safely preserve personal changes before switching branches.

```powershell
git fetch origin
git switch integration/patient-portal
git pull --ff-only origin integration/patient-portal
```

For a teammate without a local branch, replace the switch command with `git switch --track origin/integration/patient-portal`. Record `git rev-parse HEAD` with the test result to identify the exact tested revision.

### 6.2 Prepare the environment

1. Stop development FastAPI, Vite and running workers (`Ctrl+C` in their terminals).
2. Disconnect DBeaver and other clients from `vitanex`.
3. Keep Docker Desktop and PostgreSQL running; verify using `docker ps`.
4. Ensure ports 8011 and 5174 are free. Do not start separate development servers during the run.
5. Run from the repository root, not the frontend directory.

### 6.3 Run the entire suite

```powershell
python tests/frontend/run_auth_ui.py
```

Enter `YES` at the local synthetic database prompt, then enter the PostgreSQL admin password at the hidden prompt. The runner executes backend/data/workers, the two browser modes, and a temporary production build. Browser automation is headless by default; a visible browser is optional.

Expected successful stage summary for this baseline:

```text
backend + data + workers: PASS (exit 0)
reset-enabled: PASS (exit 0)
reset-disabled: PASS (exit 0)
production frontend build: PASS (exit 0)
```

### 6.4 Targeted execution commands

| Purpose | Command (repository root) |
|---|---|
| Backend/data/workers only | `python tests/frontend/run_auth_ui.py --backend-only` |
| Both UI modes plus build | `python tests/frontend/run_auth_ui.py --ui-only` |
| Visible browser, both modes | `python tests/frontend/run_auth_ui.py --ui-only --headed` |
| Reset enabled only (UI + build) | `python tests/frontend/run_auth_ui.py --ui-only --reset-enabled` |
| Reset disabled only (UI + build) | `python tests/frontend/run_auth_ui.py --ui-only --reset-disabled` |
| One BP test, visible browser | `python tests/frontend/run_auth_ui.py --ui-only --headed --reset-enabled --grep "M2-VITAL-1 type"` |
| All vital submission and isolation cases | `python tests/frontend/run_auth_ui.py --ui-only --headed --reset-enabled --grep "M2-VITAL\|M2-PORTAL-03"` |

`--grep` requires `--ui-only` and skips the production build. The last two commands were successfully used to debug the original locator failure. Other options are documented from the runner source.

### 6.5 Reports and troubleshooting

From the frontend directory:

```powershell
cd frontend
npx.cmd playwright show-report ../tests/frontend/playwright-report-auth-reset-enabled
# Or, for the other mode:
npx.cmd playwright show-report ../tests/frontend/playwright-report-auth-reset-disabled
```

Generated HTML reports are in `tests/frontend/playwright-report-auth-reset-enabled/` and `tests/frontend/playwright-report-auth-reset-disabled/`; screenshots and error context are in corresponding `test-results-auth-*` directories. A targeted run can overwrite the previous report for that mode. Save any needed evidence outside generated folders before rerunning. Share a sanitized terminal summary, the revision, and the first failure's error context with the team. Do not commit generated reports, screenshots, caches, `.env`, virtual environments or node_modules.

## 7. Database isolation and cleanup

The default run creates three separate `vitanex_ui_test_<12 hex>` database clones from the local source: one backend clone and one for each UI mode. The backend coordinator audits its clone before resetting fixture tables; browser tests create and mutate data only in their respective clones. The runner checks the local source database name, uses separate test server ports (FastAPI 8011, Vite 5174), and drops created clones in cleanup blocks. The source database is intended to remain unchanged. This is not a guarantee against every abnormal termination; if the process is forcibly killed, check for leftover test databases before rerunning. Never drop `vitanex` or use the suite against production or real patient data. The final browser logs confirm both UI clones were removed.

## 8. Warnings, limitations and remaining work

- Vite emitted optional unresolved-import warnings for `esbuild` and `@vitejs/devtools/config`; both UI modes and build nevertheless passed.
- The production JavaScript bundle was 781.19 kB (227.03 kB gzip); chunk-size warning is a candidate for later performance optimization. The temporary output directory warning was non-blocking.
- The tests use one Playwright worker, not a concurrent load benchmark. Do not interpret a passing suite as measured production scalability or comprehensive security certification.
- Dedicated Wellness UI (Steps/Sleep trends) and complete Member 3 clinician screens and follow-up design remain pending; existing wellness reading submission and basic clinical routes are covered only as described above.
- Raw glucose dashboard display, exhaustive pixel-level visual checks, hosted deployment, concurrent performance and server-side JWT revocation are not established by this run. Reconcile manual wellness entry authorization with the design before final release.
- Member 2's later data-loading documentation is intentionally deferred from this integration milestone; the test runner does not require that document.

## 9. Team review and merge criteria

- [x] Local Member 1 / available Member 2 implementation integrated and manually reviewed.
- [x] Final combined automated regression: 108 passed, 0 failed, 10 intentional skips.
- [x] Backend/data/workers and production build passed.
- [ ] Commit only intended source, test and documentation files and push `integration/patient-portal`.
- [ ] Teammates check out the pushed branch, run the suite locally, review completed pages and report any discrepancy against the recorded revision.
- [ ] Review pull request into `main`; merge after team approval and resolving any conflicting changes. Rerun regression if code changes.
- [ ] Integrate and validate remaining Wellness and clinical UI functionality in subsequent work.

**Evidence basis:** December 5, 2026 local final integration terminal output, preceding targeted regression output, corrected `auth-modals.spec.mjs` and `run_auth_ui.py`, and disposable backend coordinator. The final upload begins partway through the enabled UI run; stage exit summaries and browser totals are present. No Git commit hash or remote push has been verified for this baseline yet.

## Final browser regression verification — December 7, 2026

The integrated patient and clinician application was verified
using the Playwright browser regression suite.

| Configuration | Initial passes | Initial failures | Intentional skips |
|---|---:|---:|---:|
| Password reset enabled | 54 | 3 | 2 |
| Password reset disabled | 49 | 2 | 8 |
| Total | 103 | 5 | 10 |

All five initial failures were resolved through targeted reruns
after correcting outdated heading assertions.

The corrected assertions reference the integrated application
headings Clinical Overview and My Follow-ups.

Final recorded outcome: 108 successful browser test cases,
zero unresolved failures and ten intentional configuration-based
skips across the full and targeted executions.

No application functionality was changed to resolve these
assertion failures. A complete browser rerun after the corrections
was not performed.

### Environment and test isolation

The verification used:

- Native ARM64 Node.js 20.20.2 on macOS.
- npm 10.8.2.
- Playwright 1.65.2 with Chromium.
- PostgreSQL 14 local integration environment.
- A populated synthetic source database.
- Disposable database clones for browser test execution.

Native Node.js resolved the architecture mismatch between
the earlier Intel Node.js process and ARM64 Python dependencies.

The browser runner accepts the approved populated synthetic
validation database as a cloning source. Tests execute against
disposable clones rather than modifying the source database.

The production build and disposable database cleanup completed
successfully.

### Functional coverage

The integrated regression covers authentication, registration,
session handling, role-based navigation, patient profiles,
clinical workflows, monitoring, vital readings, devices,
notifications and patient-facing application features.

Wellness calculation logic was additionally verified through
11 dedicated frontend tests.

Final cloud-hosted browser verification remains a separate
deployment activity.
