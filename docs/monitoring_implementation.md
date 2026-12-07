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
- The existing dashboard and dedicated adherence API use
  separate implementations of the same calculation.
- External notification delivery and clinical production
  deployment are outside the current project scope.
- Full-scale concurrent worker throughput has not been benchmarked.
- The updated schema has been installed from scratch, but a new
  full-scale synthetic load on that exact schema remains unverified.
- Clinician frontend integration and final team-wide verification
  are separate from the completed backend verification.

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

Use an isolated PostgreSQL database for installation and
integration verification.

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
