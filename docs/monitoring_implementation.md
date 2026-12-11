# Monitoring Implementation and Verification

## 1. Overview

VitaNex implements a database-backed monitoring lifecycle that
connects clinician-defined monitoring plans and schedules with
patient vital readings, scheduled reading occurrences, adherence
calculations, and overdue notifications.

The implementation supports:

- Clinician management of assigned patients' monitoring plans.
- Creation, modification, pausing, and ending of monitoring schedules.
- Patient and clinician retrieval of scheduled reading occurrences.
- Automatic generation and evaluation of scheduled occurrences.
- Matching of eligible vital readings to scheduled occurrences.
- Reconciliation of missed occurrences when delayed readings arrive.
- Patient overdue notifications and clinician escalation.
- Date-based and vital-specific adherence calculations.
- Database-level integrity, role-based access control, and row-level security.

## 2. Database Design

### Monitoring plans and schedules

Monitoring plans define the patient, responsible clinician, monitoring
period, and plan status.

Monitoring schedules define the required vital type, measurement
frequency, expected source, optional device, grace period, and
optional escalation delay.

Supported scheduling frequencies are:

- DAILY
- SPECIFIC_DAYS
- INTERVAL

The schedule effective_from timestamp identifies when the current
schedule configuration becomes effective.

Changes to relevant scheduling attributes refresh this timestamp.
Unchanged scheduling configurations retain their effective timestamp.

### Scheduled reading occurrences

Scheduled reading occurrences represent individual expected
measurement events.

Each occurrence records its due time, grace deadline, lifecycle
status, and optional matched vital reading.

New occurrences also preserve snapshots of:

- Expected measurement source.
- Expected device, where applicable.
- Escalation delay.

These snapshots prevent subsequent schedule modifications from
retroactively changing historical measurement expectations.

Legacy synthetic occurrences without snapshots use the associated
schedule configuration as a compatibility fallback.

### Occurrence lifecycle

| Status | Meaning |
|---|---|
| PENDING | Expected measurement has not yet been matched or marked missed. |
| COMPLETED | An eligible vital reading has been matched. |
| MISSED | The grace deadline has passed without an eligible reading. |
| CANCELLED | A future occurrence was invalidated by a monitoring configuration change. |

Supported lifecycle transitions include:

- PENDING to COMPLETED.
- PENDING to MISSED.
- PENDING to CANCELLED for affected future occurrences.
- MISSED to COMPLETED through delayed-reading reconciliation.

A reconciled occurrence retains its original missed_at timestamp.

Historical notifications are preserved after reconciliation.

## 3. Occurrence Generation and Evaluation

### Generation

The occurrence generation worker creates scheduled measurement
events for active monitoring configurations.

The default generation horizon is seven days.

Generation respects:

- Monitoring plan dates and status.
- Monitoring schedule status.
- Schedule effective timestamp.
- Daily, weekday-specific, and interval frequencies.
- Existing non-cancelled occurrences.

Interval schedules use a stable plan-start anchor.

A partial unique index prevents duplicate non-cancelled
occurrences for the same schedule and due timestamp.

Repeated generation is safe and does not create duplicate active
occurrences.

### Evaluation

An eligible reading must satisfy all applicable conditions:

- Belongs to the patient associated with the monitoring plan.
- Matches the scheduled vital type.
- Has VALID quality status.
- Was recorded within the occurrence's due-to-grace window.
- Has been received by the evaluation time.
- Matches the expected measurement source.
- Matches the expected device when device measurement is required.
- Has not already been matched to another occurrence.

Occurrences are evaluated in due-time order, with deterministic
identifier-based ordering for ties.

A unique matched_reading_id constraint prevents a single reading
from satisfying multiple occurrences.

Database triggers independently enforce reading compatibility.

Unmatched pending occurrences become missed after their grace
deadline passes.

### Late-reading reconciliation

A delayed reading may reconcile a previously missed occurrence
when its recorded measurement time satisfies the original
measurement window and other eligibility conditions.

The occurrence becomes COMPLETED while retaining its original
missed_at timestamp.

The system does not erase previously issued notifications.

## 4. Schedule Changes and Historical Integrity

Relevant schedule changes invalidate affected future pending
occurrences.

Database triggers perform the cancellation and refresh the
effective schedule timestamp.

Changes to monitoring plan dates or status also refresh the
affected monitoring schedules.

Historical occurrences are retained rather than deleted.

Completed and missed historical occurrences are not rewritten
by future schedule configuration changes.

Transaction-level advisory locks coordinate monitoring plan and
schedule changes with occurrence generation, evaluation, and
overdue notification creation.

This reduces race conditions between configuration changes and
background processing.

## 5. Notifications and Escalation

The notification worker creates patient overdue notifications
for missed occurrences whose grace deadline has passed.

Clinician escalation occurs when the applicable escalation
delay has elapsed.

New occurrences use the stored escalation-delay snapshot.
Legacy occurrences use the current schedule configuration
when the snapshot is unavailable.

An explicitly disabled escalation setting does not create a
clinician escalation.

Cancelled, completed, and pending occurrences do not generate
new missed-reading notifications.

Repeated worker execution prevents duplicate overdue and
escalation notifications for the same occurrence and recipient.

Notification delivery is implemented as an in-application
simulation rather than an external clinical messaging service.

## 6. Adherence Calculation

Adherence is calculated over a requested date range, optionally
restricted to a vital type.

The calculation includes occurrences that are already due.

Cancelled occurrences are excluded.

Evaluated occurrences = Completed + Missed

Adherence percentage = 100 * Completed / Evaluated occurrences

Pending due occurrences are reported separately and excluded
from the evaluated denominator.

When no evaluated occurrences exist, the adherence percentage
is null rather than zero.

A reconciled occurrence contributes to the completed count.

The default adherence window is the most recent 30 calendar
days, including the current UTC date.

The maximum requested window is 366 inclusive calendar days.
Future adherence dates are rejected.

The dedicated adherence API was verified against the existing
patient dashboard calculation.

## 7. Security and Access Control

The implementation combines API authorization, PostgreSQL
role-based access control, row-level security, column-level
permissions, and integrity triggers.

| Role | Monitoring access |
|---|---|
| Patient | Read own monitoring information and permitted occurrence fields. |
| Clinician | Read assigned patients' monitoring information and manage authorized plans and schedules. |
| System service | Generate and evaluate occurrences and process notifications. |

Patient and clinician roles cannot directly modify occurrence
evaluation status or matched readings.

Restricted internal occurrence fields, including matched_reading_id
and last_evaluated_at, are not exposed through patient retrieval.

The system service receives the permissions required for
occurrence generation and evaluation but cannot update an
existing occurrence's historical grace deadline.

Clinician requests for unassigned patients return HTTP 404.

Unauthenticated requests and incorrect-role requests to the
new monitoring retrieval endpoints return HTTP 401.

The API uses parameterized SQL and transaction-local access
context.

## 8. Verification Results

Verification was performed using PostgreSQL 14.8 in Docker
and isolated validation databases.

### Automated regression tests

| Test suite | Result |
|---|---:|
| Combined targeted backend regression suite | 149 passed |
| Occurrence scheduling unit tests, included above | 24 passed |
| Monitoring occurrence access tests, included above | 11 passed |
| Authenticated monitoring retrieval integration checks | 49 passed |
| Database occurrence integrity checks | 14 passed |

The authenticated integration checks verified:

- Authentication and role restrictions.
- Assigned and unassigned clinician access.
- Patient-to-patient isolation.
- Occurrence pagination and filtering.
- Restricted column protection.
- Adherence calculations.
- Agreement between patient and clinician results.
- Agreement with the existing patient dashboard.
- Invalid date and query parameter rejection.
- Empty adherence windows.

The 49 authenticated checks were executed as a local integration
verification script. They are separate from the permanent
149-test regression suite.

### Example adherence verification

The following values were obtained from deliberately constructed
integration fixtures for November 8 through December 7, 2026,
using UTC dates.

| Metric | Patient 1 | Patient 2 |
|---|---:|---:|
| Completed | 1 | 1 |
| Missed | 8 | 0 |
| Pending due | 0 | 1 |
| Evaluated | 9 | 1 |
| Adherence | 11.11% | 100.00% |

These values demonstrate calculation correctness and do not
represent actual patient outcomes.

The figures were captured before the subsequent late-reading
reconciliation verification.

### Lifecycle verification

The integration tests verified:

- Future occurrence cancellation after relevant schedule changes.
- Preservation of historical occurrences.
- No-op schedule updates retaining the effective timestamp.
- Plan and schedule lifecycle changes.
- Duplicate occurrence prevention.
- Single-use reading matching.
- Rejection of incompatible readings.
- Rejection of QUESTIONABLE, INVALID, and QUARANTINED readings.
- Device-based reading reconciliation.
- Manual reading reconciliation.
- Escalation-delay snapshot behavior.
- Legacy occurrence compatibility.
- Notification idempotency.
- Advisory-lock coordination.

### Historical notification preservation example

Occurrence 1126 was initially MISSED.

Its patient overdue notification (ID 1) and clinician escalation
notification (ID 5) had already been dispatched.

A delayed valid manual SpO2 reading was submitted through the
patient API and received HTTP 201 with reading ID 130.

After worker execution:

- Occurrence 1126 became COMPLETED.
- Reading 130 became its matched reading.
- The original missed_at timestamp was preserved.
- A completed_at timestamp was recorded.
- Both original notifications retained their identifiers,
  recipients, status, creation timestamps, and sent timestamps.
- No duplicate overdue or escalation notifications were created.

### Fresh database installation

The complete database setup was executed against a newly
created isolated database.

| Validation | Result |
|---|---|
| SQL setup files executed | 18 |
| Public tables | 22 |
| Seeded vital types | 9 |
| Monitoring trigger event registrations | 15 |
| Monitoring tables with RLS enabled | 3 of 3 |
| Explicit seed and permission assertions | 6 passed |

The 15 trigger registrations include separate event registrations
for triggers handling multiple SQL operations.

The installation confirmed that the updated schema, constraints,
triggers, indexes, and security permissions do not depend on
incremental changes to the previous integration database.

The fresh database verification did not include a new full
synthetic data load.

## 9. Performance Observations

A complete worker cycle on the small isolated integration
database completed in approximately 0.295 seconds.

This measurement represents a local execution and is not a
production throughput or concurrent-user benchmark.

A separate read-only EXPLAIN ANALYZE benchmark evaluated the
legacy occurrence candidate-selection query against the larger
synthetic dataset.

| Metric | Observed value |
|---|---:|
| Vital readings | 1,175,055 |
| Scheduled reading occurrences | 1,236,900 |
| Missed occurrences | 197,903 |
| Candidate occurrences returned | 581 |
| Query planning time | 2.946 ms |
| Query execution time | 316.231 ms |
| Parallel workers | 2 |

The candidate count is not equivalent to the number of
occurrences that can ultimately be matched because readings
cannot satisfy multiple occurrences.

The benchmark used an administrative database connection and
legacy schedule-based eligibility logic. It is not a benchmark
of the final complete worker under service-role permissions.

The query plan used parallel scans and a batched hash anti-join.

A higher work_mem trial encountered the Docker shared-memory
limit. The default 4 MB setting was retained without changing
the PostgreSQL container configuration.

See data_loading_metrics.md and query_performance_notes.md
for the existing dataset and query performance documentation.

## 10. Design Decisions and Trade-offs

| Decision | Alternative considered | Rationale and trade-off |
|---|---|---|
| Persist scheduled occurrences | Calculate expected events dynamically | Supports historical adherence and notification auditing but increases storage requirements. |
| Preserve occurrence configuration snapshots | Always read current schedule settings | Prevents retroactive changes to measurement expectations but introduces additional columns. |
| Cancel affected future occurrences | Delete and regenerate occurrences | Preserves lifecycle history at the cost of retaining cancelled rows. |
| Enforce matching in PostgreSQL and application logic | Application-only validation | Provides stronger integrity across access paths but adds trigger complexity. |
| Match each reading to at most one occurrence | Allow reading reuse | Prevents inflated adherence but requires deterministic matching. |
| Reconcile delayed valid readings | Keep missed status permanently | Corrects adherence while preserving the original missed timestamp and notifications. |
| Coordinate lifecycle operations with advisory locks | Allow independent concurrent lifecycle operations | Reduces race conditions but serializes monitoring lifecycle operations. |
| Generate a rolling occurrence horizon | Generate the entire monitoring period immediately | Limits unnecessary future records but requires regular worker execution. |
| Exclude pending and cancelled occurrences from adherence denominator | Count all expected occurrences as failures | Avoids treating unresolved or cancelled measurements as missed. |
| Use UTC scheduling | Patient-local timezone scheduling | Provides consistent evaluation but does not support personalized timezone scheduling. |

## 11. Known Limitations

- The lifecycle advisory lock is global and may limit throughput
  at larger deployment scales.
- Occurrence generation may revisit previously evaluated schedule
  windows as monitoring periods grow.
- Historical synthetic occurrences without configuration snapshots
  rely on legacy schedule-based compatibility behavior.
- Delayed-reading reconciliation does not currently impose a
  separate maximum late-arrival cutoff.
- Monitoring plan history is not a complete version-by-version
  configuration audit trail.
- Monitoring plan and schedule history endpoints are not paginated.
- Device compatibility is validated by the API; not every
  compatibility rule is independently enforced in PostgreSQL.
- Patient reassignment with an existing active monitoring plan
  requires coordinated plan lifecycle management.
- Both dashboards and the dedicated adherence API share the calculation in `backend/services/monitoring_adherence.py`.
- External notification delivery and medically validated clinical deployment are outside the project scope. The hosted service is a synthetic academic demonstration.
- Full-scale concurrent worker throughput has not been benchmarked.
- The updated schema was installed from scratch and successfully
  loaded with the complete synthetic dataset on December 7, 2026.
  All synthetic count and relationship checks passed across
  22 application tables and 3,652,304 records. The combined SQL
  loading duration was 51.729 seconds, with a final database size
  of 636 MB. See data_loading_metrics.md for detailed results.
- The December 7 fixture is historical. See the [December 11 release verification](patient_portal_verification.md#measurement-validation-release--december-11-2026) for final frontend and hosted smoke coverage.

## 12. Implementation Files

### Backend

- backend/auth/access_context.py
- backend/schemas/monitoring.py
- backend/api/monitoring.py
- backend/api/clinicians.py
- backend/api/vitals.py
- backend/api/devices.py
- backend/services/occurrence_schedule.py
- backend/services/occurrence_worker.py
- backend/services/notification_worker.py
- backend/services/run_workers.py

### Database

- database/schema/03_monitoring_schedule.sql
- database/schema/04_clinical_tables.sql
- database/constraints/01_core_integrity.sql
- database/constraints/03_clinical_integrity.sql
- database/security/07_monitoring_permissions.sql
- database/setup_database.sql

### Automated tests

- tests/backend/test_clinician_device_access.py
- tests/backend/test_clinician_vital_access.py
- tests/backend/test_clinician_monitoring_access.py
- tests/backend/test_monitoring_schemas.py
- tests/backend/test_occurrence_schedule.py
- tests/backend/test_monitoring_occurrence_access.py

## 13. Reproduction

Use an isolated PostgreSQL 18.7 database and the [verified local setup](../README.md#reproduce-locally) for installation and integration verification.

Execute database/setup_database.sql using psql with
ON_ERROR_STOP enabled.

The setup includes SQL files that manage their own transactions.
Do not assume that the complete setup is a single atomic
transaction.

Configure the existing API and worker database credentials
without committing passwords to the repository.

Run the targeted backend regression suite:

```bash
python -m unittest \
tests/backend/test_clinical_schemas.py \
tests/backend/test_vital_schemas.py \
tests/backend/test_patient_api_auth.py \
tests/backend/test_patient_device_access.py \
tests/backend/test_patient_monitoring_access.py \
tests/backend/test_clinician_vital_access.py \
tests/backend/test_clinician_device_access.py \
tests/backend/test_clinician_monitoring_access.py \
tests/backend/test_monitoring_schemas.py \
tests/backend/test_occurrence_schedule.py \
tests/backend/test_monitoring_occurrence_access.py


```

Expected result: 149 tests passed.

Execute one background worker cycle using the configured
system-service database login:

```bash
python -m backend.services.run_workers
```

The worker pipeline generates and evaluates occurrences before
processing clinical rules, notifications, escalation, and
notification dispatch.

See clinical_runbook.md for existing worker configuration
and execution instructions.

---

## 14. Full-Scale Monitoring Performance Optimization

**Verification date:** December 7, 2026

Subsequent full-scale testing identified performance
bottlenecks in adherence calculations and scheduled
occurrence retrieval under row-level security.

The performance observations in Section 9 are retained
as historical measurements. The following results describe
the subsequent optimized implementation.

### 14.1 Shared Adherence Calculation

The shared adherence service is implemented in:

    backend/services/monitoring_adherence.py

Patient and clinician dashboard and adherence endpoints
reuse this implementation.

The query first identifies authorized monitoring schedules
and then calculates occurrence-level aggregates using
correlated LATERAL queries.

Cancelled occurrences are excluded, allowing the existing
partial unique occurrence index to be reused.

The adherence calculation, reporting-window semantics,
pending-due counts and null-percentage behavior remain
unchanged.

### 14.2 Optimized Occurrence Retrieval

The occurrence-listing implementation is located in:

    backend/api/monitoring.py

Authorized schedules are identified before retrieving
occurrence records.

A correlated LATERAL query retrieves date- and status-filtered
occurrences for each schedule.

The per-schedule limit is the requested limit plus offset.

The final global result is ordered by due_at descending
and occurrence_id descending before applying pagination.

The additional non-partial composite index is defined in:

    database/indexes/05_monitoring_indexes.sql

It is included in the standard database setup.

The index supports complete monitoring history, including
cancelled occurrences, while the existing partial unique
index remains responsible for non-cancelled slot uniqueness.

### 14.3 Final Performance Measurements

| API request | Before | After |
|---|---:|---:|
| Patient dashboard | 53.911 s | 63.85 ms |
| Patient occurrences - current | 54.058 s | 57.18 ms |
| Patient occurrences - historical | 52.817 s | 22.91 ms |
| Clinician occurrences - current | 46.825 s | 41.61 ms |
| Clinician occurrences - historical | 52.196 s | 22.46 ms |

The optimized clinician dashboard completed in approximately
1.17 seconds across 50 assigned patients.

The additional index increased the measured database size
from 636 MB to 684 MB.

### 14.4 Verification

- All 149 backend regression tests passed.
- Ten dashboard/adherence API requests passed.
- Twenty-three occurrence API requests passed.
- Independent historical adherence counts matched API results.
- Patient and assigned-clinician results matched.
- Pagination preserved ordering without duplicate records.
- Vital-type and status filtering returned expected results.
- Unassigned, unauthenticated and cross-role access was blocked.
- Existing RLS policies were retained.
- Patient dashboard rendering was visually verified.

### 14.5 Remaining Limitations

These results represent local sequential measurements.

Nonempty pending and cancelled occurrence retrieval after
optimization has not been verified on the full-scale dataset.

Concurrent workloads, cloud deployment latency, large-offset
pagination, active-plan next-occurrence query performance
and index write overhead require additional benchmarking.

A fresh full-scale data load including the new index has
not been timed again.

See [Query Performance Notes](query_performance_notes.md)
for the complete performance investigation and
[Data Loading and Storage Metrics](data_loading_metrics.md)
for updated storage measurements.

## 15. Reproducible monitoring lifecycle integration testing

### Verification results — December 7, 2026

The complete monitoring lifecycle was verified in a single
consolidated execution against a freshly initialized PostgreSQL
integration database containing 22 tables and nine vital types.

Permanent integration test:
`tests/backend/test_monitoring_lifecycle_integration.py`

| Check | Verification | Result |
|---|---|---|
| L01 | Plan creation, duplicate prevention and access isolation | PASS |
| L02 | Schedule creation, input validation and patient isolation | PASS |
| L03 | Occurrence generation and idempotency | PASS |
| L04 | Schedule modification, cancellation and regeneration | PASS |
| L05 | Missed readings, notifications and late reconciliation | PASS |
| L06 | Adherence consistency, dashboard accuracy and security | PASS |
| L07 | Plan completion and historical data preservation | PASS |

Result: 7/7 integration check groups passed.

### Testing approach

The test uses the existing integration fixture and session helpers,
authenticated patient and clinician API requests, actual occurrence
workers, notification workers and database-level assertions.

The fixture creates two clinicians and two patients with distinct
clinician assignments. Monitoring plans and schedules are created
through authenticated clinician APIs.

A synthetic historical occurrence is inserted to simulate an overdue
reading without requiring a real-time waiting period. This is a
controlled test fixture, not a production occurrence-generation path.

The test verifies that:

- Repeated occurrence generation does not create duplicate slots.
- Schedule changes cancel superseded future occurrences.
- Replacement occurrences reflect the updated schedule.
- Overdue occurrences are marked MISSED.
- Patient reminders and clinician escalations are generated once.
- Notification dispatch completes successfully.
- Out-of-window measurements cannot satisfy missed occurrences.
- Delayed submission of an in-window measurement reconciles the
  occurrence to COMPLETED while preserving missed_at.
- Patient and clinician adherence results agree.
- Dashboard adherence agrees with the dedicated adherence API.
- Unassigned clinicians and unauthorized users are denied access.
- Plan completion cancels future pending occurrences while preserving
  completed and cancelled occurrence history.

### Reproduction instructions

Initialize a fresh, empty local integration database using the current
database/setup_database.sql and its referenced scripts.

Run from the repository root with the Python virtual environment active:

```bash
DB_HOST=localhost \
DB_PORT=55444 \
DB_NAME=vitanex_integration_test_lifecycle_v2 \
DB_WORKER_USER=vitanex_worker \
VITANEX_LOCAL_RESET_DEMO=false \
VITANEX_LOCAL_EMAIL_CHANGE_DEMO=false \
PYTHONPATH="$PWD" \
python tests/backend/test_monitoring_lifecycle_integration.py
```

Use a new, empty database with the required integration-test name
prefix for each subsequent execution. The database name above
identifies the verified execution and must not be reused while populated.

The runner requires database confirmation and administrator credentials.
Worker credentials are required for actual background-worker execution.

Test records are committed to the isolated database and retained for
inspection. No automatic database cleanup is performed.

### Scope and limitations

The consolidated execution confirms functional lifecycle correctness,
role-based isolation and worker idempotency for the tested scenarios.

It does not constitute a concurrent workload stress test or a
production-scale worker throughput benchmark.

The seven lifecycle groups are counted once in the overall regression
summary, despite their successful repeated verification.
