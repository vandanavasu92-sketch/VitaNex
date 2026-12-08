# Query Performance Notes

## Environment

Benchmarks were run locally on PostgreSQL 14.8 using synthetic VitaNex data. Timings are individual `EXPLAIN ANALYZE` observations, not API response times or repeated benchmark averages.

## Vital Reading History

Index: `ix_vital_reading_patient_history`

| Test | Execution time |
|---|---:|
| Before index, PostgreSQL administrator | 92.250 ms |
| After index, PostgreSQL administrator | 0.734 ms |
| Indexed parent query, patient RLS | 1.232 ms |
| Indexed joined query, patient RLS | 2.611 ms |

The indexed administrator query was substantially faster in this local observation. The patient-role measurements confirm that the indexed queries were tested with RLS enabled; they are not before-and-after RLS comparisons.

## Device Status History

Index: `ix_device_status_history_device_time`

Indexed columns: `device_id, occurred_at DESC, device_event_id DESC`

The test table contained 14,400 events across 7,200 devices. The query retrieved one device's history, ordered newest first, with `LIMIT 50 OFFSET 0`.

| Test | Query plan | Execution time |
|---|---|---:|
| Before index, PostgreSQL administrator | Sequential scan and sort | 1.880 ms |
| Trial index, PostgreSQL administrator | Index scan; no separate sort | 0.430 ms |
| Permanent index, patient RLS | Index scan with RLS filter | 1.892 ms |

The administrator's pre-index scan examined the table and discarded 14,398 rows. The indexed plan used the device ID to locate the two matching events. The patient-role plan also used the index while applying the RLS visibility filter.

## Clinical Workflow Queries

Clinical query performance was evaluated using
`tests/backend/clinical_query_performance.sql` with
`EXPLAIN (ANALYZE, BUFFERS)` on PostgreSQL 14.8.

### Synthetic Data Loading

A fresh synthetic database, `vitanex_performance_test`, was created
using `setup_demo_database.py`.

| Metric | Result |
|---|---:|
| Core and monitoring loading time | 75.229 seconds |
| Clinical workflow loading time | 2.879 seconds |
| Clinical records generated | 37,620 |
| Clinical tables populated | 8 |
| Synthetic data validation | PASS |

All expected clinical row counts and relationship validation checks
passed.

### Initial Performance Results

The initial measurements were collected after clinical workflow
and worker verification.

| Query | Rows returned | Planning time | Execution time |
|---|---:|---:|---:|
| Clinician alert dashboard | 83 | 6.650 ms | 5.418 ms |
| Patient clinical history | 6 | 3.055 ms | 3.891 ms |
| Clinician notification inbox | 126 | 0.512 ms | 13.367 ms |
| Overdue follow-ups | 515 | 0.084 ms | 0.248 ms |
| JSONB clinical notes | 900 | 0.548 ms | 4.747 ms |

### Fresh Database Performance Baseline

| Query | Rows returned | Planning time | Execution time |
|---|---:|---:|---:|
| Clinician alert dashboard | 64 | 1.718 ms | 2.807 ms |
| Patient clinical history | 6 | 1.472 ms | 1.119 ms |
| Clinician notification inbox | 90 | 0.346 ms | 4.533 ms |
| Overdue follow-ups | 85 | 0.063 ms | 0.143 ms |
| JSONB clinical notes | 900 | 1.720 ms | 1.751 ms |

### Notification Inbox Index Optimization

Index: `idx_notification_clinician_inbox`

Indexed columns: `recipient_clinician_id, created_at DESC`

Partial index predicate: `status IN ('PENDING', 'SENT')`

The same notification inbox query was evaluated before and after
creating the experimental index within a transaction on the fresh
synthetic database.

| Metric | Before index | After index |
|---|---:|---:|
| Execution time | 4.298 ms | 0.162 ms |
| Planning time | 1.111 ms | 0.154 ms |
| Shared buffer accesses | 276 | 20 |
| Rows returned | 90 | 90 |
| Query plan | Sequential scan | Bitmap index and heap scan |

The indexed query demonstrated a 96.23% reduction in execution
time, approximately 26.53 times faster in this individual
comparison.

The experimental index was rolled back after testing. Its
definition was subsequently added to
`database/indexes/02_clinical_indexes.sql`, preserving all six
existing clinical integrity indexes.

### Query Plan Observations

- PostgreSQL selected sequential scans for all five baseline
  clinical queries.
- The alert dashboard and patient clinical history queries
  used hash joins.
- All five baseline queries used in-memory quicksort without
  reported disk spills.
- The notification inbox baseline scanned 12,600 records and
  returned 90 matching notifications.
- The experimental notification index reduced shared buffer
  accesses from 276 to 20.
- The JSONB containment query matched all 900 clinical notes
  in the fresh database, making a sequential scan reasonable
  for the observed filter selectivity.
- All five fresh database baseline queries completed in under
  5 ms.

### Clinical Performance Limitations

- Measurements were collected using the PostgreSQL
  administrator role.
- Loading durations and query timings represent individual
  local observations rather than repeated benchmark averages.
- Initial and fresh database measurements represent different
  database states and are not controlled before-and-after
  comparisons.
- The notification inbox index comparison used the same query
  and dataset, but cache conditions may have differed.
- The six clinical unique indexes enforce data integrity and
  were not removed for performance testing.
- Clinical-role RLS performance, concurrent workloads, index
  storage overhead, write overhead, and API response times
  were not measured.
- The updated full database setup containing the new
  notification index has not yet been rerun.
- These results do not establish production-scale performance.

## Deployment and Limitations

- Fresh setup was validated on PostgreSQL 14.8 using `vitanex_setup_validation`. The synthetic-data count and relationship checks passed, and `pg_indexes` confirmed the device-history index definition.
- Existing databases must apply the new index script separately if the index is absent.
- Cache conditions differed between observations. No repeated, concurrent, or production-scale benchmark was performed.
- No pre-index patient-RLS timing was recorded, so an RLS speedup cannot be calculated.
- Index storage and write overhead were not measured.

---

## Full-Scale Monitoring and Dashboard Performance Optimization

**Verification date:** December 7, 2026

### 1. Executive Summary

Full-scale application testing identified significant performance
bottlenecks in monitoring adherence and scheduled occurrence retrieval
under PostgreSQL row-level security (RLS).

The queries were optimized by restricting retrieval to authorized
patient schedules before accessing the scheduled occurrence table.

The adherence optimization reused an existing partial index.
Occurrence retrieval required an additional non-partial composite index
to support complete monitoring history, including cancelled occurrences.

Key results:

- Patient dashboard API: 53.911 seconds to 63.85 milliseconds.
- Patient dashboard observed speedup: 844.3x.
- Historical patient occurrence API: 52.817 seconds to 22.91 milliseconds.
- Historical clinician occurrence API: 52.196 seconds to 22.46 milliseconds.
- Maximum observed API speedup: 2323.7x.
- Additional database storage: approximately 48 MB (7.5%).
- Existing RLS policies and authorization checks retained.
- All 149 backend regression tests passed.

### 2. Benchmark Environment

| Parameter | Value |
|---|---|
| Database engine | PostgreSQL 14.8 |
| Environment | Local Docker container |
| Database | vitanex_monitoring_validation |
| Application framework | FastAPI |
| Database access | psycopg |
| API measurement | Authenticated FastAPI TestClient |
| SQL measurement | EXPLAIN (ANALYZE, BUFFERS) |
| Time zone | UTC |
| Clinicians | 60 |
| Patients | 3,000 |
| Patients per clinician | 50 |
| Devices | 7,200 |
| Monitoring plans | 3,000 |
| Monitoring schedules | 23,450 |
| Vital readings | 1,175,055 |
| Scheduled reading occurrences | 1,236,900 |
| Total records | 3,652,304 |
| Application tables | 22 |
| Database size before new index | 636 MB |
| Database size after new index | 684 MB |

The dataset contains synthetic patient and clinician identities.
No real patient information was used.

The historical monitoring dataset covers September 1-16, 2026.
Current-window testing was performed on December 7, 2026.

### 3. Initial Performance Problem

During full-scale patient portal testing, the dashboard remained
in its loading state for approximately 54 seconds.

The dashboard eventually returned correct data, indicating a
performance problem rather than a functional failure.

API-level profiling was used to isolate the slow database operation.

| Measurement | Duration |
|---|---:|
| First dashboard API request | 53,911 ms |
| Total SQL execution during first request | 53,871 ms |
| Adherence calculation | 53,832.22 ms |
| Other 11 SQL statements combined | 38.32 ms |
| Approximate non-SQL overhead | 40 ms |
| Second dashboard API request | 53,054 ms |
| Second adherence calculation | 52,999.75 ms |

The adherence query accounted for more than 99.9% of the first
request duration.

Other dashboard operations, including patient profile retrieval,
latest readings, devices, alerts, follow-ups and notifications,
were not significant contributors to the observed delay.

### 4. Root Cause Analysis

The original adherence query joined scheduled occurrences,
monitoring schedules and monitoring plans.

Under the administrator role, PostgreSQL could evaluate the query
without applying patient-level row security restrictions.

Under the patient role, PostgreSQL selected a sequential scan of
the scheduled occurrence table and evaluated RLS-related ownership
checks across a large number of records.

The relevant RLS policy resolves occurrence ownership through
its associated monitoring schedule and plan.

Relevant security functions include:

- vitanex_can_see_patient
- vitanex_owner_monitoring_schedule
- vitanex_owner_scheduled_reading_occurrence

The combination of query structure, available indexes and
RLS-related filtering produced expensive repeated authorization
checks and buffer accesses.

This does not imply that RLS is inherently slow. The problem
was the execution plan selected for this particular query and
dataset under the enforced security context.

### 5. Original SQL Execution Plan

Current-window adherence query:

| Measurement | Administrator | Patient RLS |
|---|---:|---:|
| Execution time | 84.573 ms | 53,692.124 ms |
| Scan strategy | Parallel sequential scan | Sequential scan |
| Shared buffer hits | 455 | 11,131,351 |
| Shared buffer reads | 15,600 | 15,504 |
| Matching occurrences | 0 | 0 |

The patient-role execution removed 1,236,900 occurrence records
through filtering.

Although the reporting window contained no matching occurrences,
the original query still incurred substantial processing cost.

The administrator and patient measurements represent different
security contexts and are not a controlled comparison of
otherwise identical execution conditions.

### 6. Adherence Query Optimization

#### Strategy

The optimized query identifies the authorized monitoring plans
and schedules before calculating occurrence-level aggregates.

The final implementation uses:

1. A materialized CTE containing authorized schedules.
2. A correlated LATERAL aggregate for each schedule.
3. Explicit exclusion of cancelled occurrences.
4. Reporting-window and current-time restrictions.
5. Aggregation of completed, missed and pending-due counts.

The shared implementation is located in:

    backend/services/monitoring_adherence.py

It is reused by patient dashboard, clinician dashboard,
patient adherence and assigned-patient clinician adherence APIs.

#### Existing index reuse

The database already contained the partial unique index:

    uq_occurrence_slot
    (schedule_id, due_at)
    WHERE status <> 'CANCELLED'

Because cancelled occurrences are excluded from adherence,
the optimized query can use this existing index.

No additional index was required for adherence optimization.

The existing index also enforces uniqueness of non-cancelled
scheduled reading slots.

#### Experimental SQL measurements

| Measurement | Original patient SQL | Optimized SQL trial |
|---|---:|---:|
| Current-window execution | 53,692.124 ms | 10.208 ms |
| Historical-window execution | Not measured | 9.379 ms |
| Current-window shared buffer hits | 11,131,351 | 2,990 |
| Current-window result | No evaluated occurrences | No evaluated occurrences |

The current-window SQL trial demonstrated approximately 5260x
observed improvement.

The optimized execution plan accessed occurrences through
the existing schedule-scoped index.

For the selected patient, only eight monitoring schedules
needed to be considered.

The experimental SQL used a direct correlated LATERAL query.
The final shared implementation additionally uses a materialized
authorized-schedule CTE.

The SQL trial and final API measurements are therefore reported
separately.

### 7. Final Dashboard and Adherence API Measurements

| Endpoint | Before (ms) | After (ms) |
|---|---:|---:|
| Patient dashboard - current | 53,911.00 | 63.85 |
| Patient dashboard - historical | Not measured | 38.34 |
| Patient adherence - historical | Not measured | 32.10 |
| Clinician assigned-patient adherence | Not measured | 32.85 |
| Clinician dashboard - current | Not measured | 1,168.85 |
| Clinician dashboard - historical | Not measured | 1,159.51 |
| Patient adherence - SpO2 filter | Not measured | 18.16 |
| Clinician adherence - SpO2 filter | Not measured | 19.00 |

Patient dashboard observed improvement:

- Speedup: 844.3x.
- Response-time reduction: 99.88%.

The clinician dashboard aggregates information across 50 assigned
patients and completed in approximately 1.17 seconds.

Both dashboards met the local performance targets of one second
for the patient dashboard and two seconds for the clinician dashboard.

### 8. Independent Adherence Correctness Verification

Historical reporting period: September 1-16, 2026.

| Metric | Patient | Clinician assigned population | Patient SpO2 |
|---|---:|---:|---:|
| Completed | 386 | 18,773 | 15 |
| Missed | 86 | 3,514 | 1 |
| Pending due | 0 | 0 | 0 |
| Evaluated | 472 | 22,287 | 16 |
| Adherence | 81.78% | 84.23% | 93.75% |

Independent administrator SQL confirmed the patient and
clinician aggregate counts.

The independent clinician reference query completed in
100.983 milliseconds and covered 50 assigned patients.

Patient and assigned-clinician adherence results matched exactly.

The clinician-wide percentage is occurrence-weighted:

    adherence = completed / (completed + missed) * 100

It is not the unweighted average of individual patient percentages.

An empty reporting window correctly returns zero evaluated
occurrences and a null adherence percentage.

### 9. Scheduled Occurrence Retrieval Investigation

After optimizing adherence, full-scale testing identified a
similar bottleneck in the scheduled occurrence listing endpoints.

These endpoints retrieve individual monitoring occurrences,
rather than aggregate adherence counts.

They support:

- Historical and current reporting windows.
- Vital-type filtering.
- COMPLETED, MISSED, PENDING and CANCELLED status filtering.
- Limit and offset pagination.
- Deterministic chronological ordering.
- Patient and assigned-clinician access restrictions.

All four baseline requests returned correct results but required
approximately 47-54 seconds.

### 10. Occurrence Retrieval Optimization

#### Query restructuring

The optimized query first materializes the authorized schedules.

A correlated LATERAL subquery then retrieves matching occurrences
for each schedule.

Date and status filters are applied before the inner limit.
Vital-type filtering is applied to the authorized schedule set.

Each schedule retrieves at most:

    requested_limit + requested_offset

The final result is globally ordered by:

    due_at DESC, occurrence_id DESC

The requested limit and offset are then applied to the globally
ordered result.

The per-schedule limit preserves the global top-N result because
a record ranked below N within its own schedule cannot be ranked
within the global top N, assuming identical deterministic ordering.

#### Additional composite index

Unlike adherence, occurrence retrieval must include cancelled
occurrences when requested.

The existing partial unique index excludes cancelled records
and therefore cannot support all occurrence-listing requests.

The following non-partial B-tree index was introduced:

    CREATE INDEX IF NOT EXISTS idx_occurrence_schedule_due
    ON public.scheduled_reading_occurrence
    (schedule_id, due_at DESC, occurrence_id DESC);

Implementation file:

    database/indexes/05_monitoring_indexes.sql

The index is included in:

    database/setup_database.sql

The existing partial unique index was retained because it
enforces a separate data-integrity requirement.

#### Experimental index validation

The new index was initially created inside a transaction,
tested using the patient RLS role, and rolled back.

| Trial measurement | Result |
|---|---:|
| Index creation time | 640.760 ms |
| Index size | 50,184,192 bytes |
| PostgreSQL reported size | 48 MB |
| Current-window SQL execution | 9.273 ms |
| Historical-window SQL execution | 2.912 ms |
| Current-window rows returned | 0 |
| Historical-window rows returned | 50 |
| Current-window shared buffer hits | 2,993 |
| Current-window shared buffer reads | 5 |
| Historical-window shared buffer hits | 944 |
| Trial index rollback | Verified |

The execution plans used nested loops and schedule-scoped
index scans instead of scanning the full occurrence table.

The index condition restricted retrieval by schedule_id.
Date and RLS conditions remained filters in the observed plans.

The index was subsequently created permanently in the dedicated
validation database after the experimental results were reviewed.

### 11. Final Occurrence API Performance

| Endpoint | Before (ms) | After (ms) | Observed speedup | Reduction |
|---|---:|---:|---:|---:|
| Patient - current | 54,057.70 | 57.18 | 945.3x | 99.89% |
| Patient - historical | 52,816.96 | 22.91 | 2305.0x | 99.96% |
| Clinician - current | 46,824.56 | 41.61 | 1125.2x | 99.91% |
| Clinician - historical | 52,195.97 | 22.46 | 2323.7x | 99.96% |

All four optimized endpoints met the local target of 500 ms.

#### Additional filtered and paginated requests

| Request | Response time |
|---|---:|
| Patient page 1, 10 records | 18.55 ms |
| Patient page 2, 10 records | 17.29 ms |
| Patient page 3, 10 records | 15.94 ms |
| Patient COMPLETED filter | 16.77 ms |
| Clinician COMPLETED filter | 20.51 ms |
| Patient MISSED filter | 20.76 ms |
| Clinician MISSED filter | 21.99 ms |
| Patient PENDING filter | 14.11 ms |
| Clinician PENDING filter | 15.81 ms |
| Patient CANCELLED filter | 13.36 ms |
| Clinician CANCELLED filter | 14.38 ms |
| Patient SpO2 filter | 13.81 ms |
| Clinician SpO2 filter | 14.67 ms |
| Combined SpO2 and MISSED filter | 12.16 ms |

The historical SpO2 filter returned 16 occurrences,
including exactly one missed occurrence.

### 12. Storage and Indexing Trade-offs

| Storage metric | Before | After |
|---|---:|---:|
| Total database size | 636 MB | 684 MB |
| Occurrence table indexes | 105 MB | 153 MB |
| Occurrence table including indexes | 231 MB | 278 MB |

The additional index occupies approximately 48 MB,
increasing the database size by approximately 7.5%.

PostgreSQL display sizes are rounded independently.

Benefits:

- Substantial reduction in occurrence retrieval latency.
- Support for complete monitoring history.
- Deterministic chronological pagination.
- Existing security and integrity constraints retained.

Costs:

- Additional disk storage.
- Additional index maintenance during inserts and relevant updates.
- Potential additional cache pressure.

Write-maintenance overhead was not independently benchmarked.

The additional index was accepted because occurrence retrieval
is an important patient and clinician workflow.

Adherence optimization deliberately reused the existing partial
index rather than creating another redundant index.

### 13. Alternatives Considered

| Alternative | Decision and rationale |
|---|---|
| Disable RLS | Rejected because database-level access enforcement is required |
| Increase database resources | Not selected as the primary solution because the inefficient query plan would remain |
| Add an index for adherence | Unnecessary because the existing partial index supports non-cancelled occurrence retrieval |
| Use only the partial index for occurrence listing | Insufficient because cancelled occurrences must remain accessible |
| Denormalize patient ownership into occurrence records | Not selected because it would introduce redundant ownership data and additional consistency requirements |
| Precompute adherence summaries | Deferred because the optimized live calculation meets current requirements |
| Scope-first queries with LATERAL | Selected to restrict occurrence retrieval to authorized schedules |

### 14. Regression, Correctness and Security Verification

Following the final implementation:

- All 149 backend automated regression tests passed.
- Ten dashboard/adherence API requests passed.
- Twenty-three occurrence API requests passed.
- Patient and assigned-clinician historical results matched.
- Independent patient and clinician adherence counts matched.
- Three consecutive pages matched the corresponding first 30
  records of the larger result.
- No duplicate occurrence identifiers appeared across those pages.
- Completed and missed filters returned matching records.
- Pending and cancelled filters correctly returned empty results
  for the historical dataset.
- Vital-type and combined status filters returned expected results.
- Unassigned patient access was rejected with HTTP 404.
- Unauthenticated access was rejected with HTTP 401.
- Cross-role endpoint access was rejected with HTTP 401.

Security policies, database grants and ownership restrictions
were not weakened to obtain the performance improvements.

The patient dashboard was also visually verified in the browser
using the full-scale database after restarting the backend.

Browser rendering time was not independently instrumented.

### 15. Reproduction

Use a dedicated full-scale validation database.

The relevant source files are:

- backend/api/dashboard.py
- backend/api/monitoring.py
- backend/services/monitoring_adherence.py
- database/indexes/05_monitoring_indexes.sql
- database/setup_database.sql
- tests/backend/test_monitoring_occurrence_access.py

For a fresh database, run the standard database setup and
synthetic-data loading workflow.

For an existing validation database, apply the new index
script separately if the index is absent:

    docker exec -i rutgers_postgresql psql -X -U postgres \\
      -d vitanex_monitoring_validation -v ON_ERROR_STOP=1 \\
      < database/indexes/05_monitoring_indexes.sql

Verify the index:

    SELECT indexname, indexdef
    FROM pg_indexes
    WHERE schemaname = 'public'
      AND indexname = 'idx_occurrence_schedule_due';

Measure SQL performance using:

    EXPLAIN (ANALYZE, BUFFERS)

Use the same database role, identity context, reporting window,
query parameters and dataset when comparing query alternatives.

The tested patient and clinician identities were:

- louis.cruz@vitanex.example
- christopher.morris@vitanex.example

The demo accounts were enabled separately after bulk data loading.
Temporary passwords are not stored in this documentation.

Relevant API endpoints:

- GET /patients/me/dashboard
- GET /clinicians/me/dashboard
- GET /patients/me/monitoring-adherence
- GET /clinicians/patients/1/monitoring-adherence
- GET /patients/me/monitoring-occurrences
- GET /clinicians/patients/1/monitoring-occurrences

For historical adherence and occurrence requests, use:

    from_date=2026-09-01
    to_date=2026-09-16

For dashboard adherence, use:

    adherence_from=2026-09-01
    adherence_to=2026-09-16

Historical occurrence baseline measurements used limit=50.

Measure authenticated API requests with time.perf_counter()
around the TestClient request, excluding login time.

Use the historical reference counts in Section 8 to verify
that optimization preserves correctness.

### 16. Benchmark Limitations

- Timings are individual local sequential observations,
  not repeated benchmark averages or latency percentiles.
- Cache conditions were not controlled across all observations.
- SQL execution timings and API response timings are distinct
  measurements and must not be directly treated as equivalent.
- The measurements exclude cloud network latency.
- Concurrent workloads and production deployment performance
  have not been benchmarked.
- Index write-maintenance overhead has not been measured.
- The full-scale historical dataset contains no pending or
  cancelled occurrences; nonempty retrieval of these statuses
  after optimization remains to be verified.
- Current-window tests returned no occurrences because the
  synthetic monitoring plans cover an earlier historical period.
- Performance of the dashboard next-occurrence query with an
  active plan was not independently benchmarked at full scale.
- Large pagination offsets may still require substantial work.
- A fresh full-scale installation including the new monitoring
  index has not been timed again.
- The results demonstrate improvements in the tested environment
  and do not establish production performance guarantees.

### 17. Presentation Highlights

Suggested presentation title:

    Secure Query Optimization at Scale

Key points:

- Tested against 3.65 million database records.
- Identified RLS-related sequential scan bottlenecks.
- Restructured queries to retrieve authorized schedules first.
- Reused an existing partial index for adherence.
- Added a composite index for complete occurrence history.
- Reduced patient dashboard latency from 53.9 seconds to 63.85 ms.
- Reduced historical clinician occurrence latency from 52.2 seconds
  to 22.46 ms.
- Accepted approximately 7.5% additional database storage.
- Preserved RLS and verified results with regression tests
  and independent SQL calculations.

Suggested presentation explanation:

During full-scale testing, the patient dashboard initially took
approximately 54 seconds to load. Profiling and PostgreSQL
execution plans showed that monitoring queries were scanning
over 1.2 million scheduled occurrences while evaluating
row-level security restrictions. We restructured the queries
to identify authorized schedules first and then retrieve their
occurrences using indexed LATERAL queries. This reduced patient
dashboard API latency to approximately 64 milliseconds without
weakening security.

### 18. Technical Interview Preparation

#### Question: Describe a challenging database performance problem.

During full-scale testing of VitaNex, a remote patient monitoring
platform, I identified a patient dashboard request that took
approximately 54 seconds against a database containing 3.65
million records.

I profiled the individual SQL operations and found that the
monitoring adherence query accounted for almost the entire
request duration.

Using EXPLAIN ANALYZE with buffer statistics under the actual
patient database role, I identified a sequential scan of more
than 1.2 million scheduled occurrences, with expensive repeated
row-level security checks.

I restructured the query to identify authorized schedules first
and used correlated LATERAL queries to access their occurrences.

For adherence, I reused an existing partial index. For complete
occurrence history, I introduced a non-partial composite index
supporting schedule-scoped retrieval and deterministic pagination.

The patient dashboard response time decreased from 53.9 seconds
to approximately 64 milliseconds. Historical occurrence
retrieval decreased from approximately 53 seconds to 23
milliseconds.

I validated the optimized results against independent SQL
calculations, ran all 149 backend regression tests and confirmed
that unauthorized requests remained blocked.

The main trade-off was approximately 48 MB of additional index
storage for occurrence retrieval.

#### Question: Why did you not disable RLS?

RLS provides database-level protection against unauthorized
patient data access. Disabling it would improve some query
execution times at the expense of a core security requirement.

Instead, the query structure was changed to reduce unnecessary
processing while retaining the existing security policies.

#### Question: Why did you use a composite index?

Occurrence retrieval filters by schedule and orders records by
due time and occurrence identifier.

A composite B-tree index supports this access pattern and
deterministic chronological pagination.

The non-partial index also supports cancelled occurrences,
which are excluded from the existing partial unique index.

#### Question: Why did you retain both indexes?

The existing partial unique index enforces the uniqueness
of non-cancelled scheduled slots and supports adherence queries.

The additional non-partial index supports complete occurrence
history and chronological retrieval.

They serve different integrity and retrieval requirements.

#### Question: What does LATERAL accomplish?

A LATERAL subquery can reference columns from a preceding
FROM item.

In this implementation, the occurrence subquery references
each authorized schedule identifier, allowing PostgreSQL to
perform schedule-scoped indexed retrieval.

#### Question: Why use a materialized CTE?

The materialized CTE explicitly separates the authorized
schedule set from the subsequent occurrence retrieval.

It provides a clear scope-first execution structure and
prevents the CTE from being inlined into the larger query.

Materialization is not universally faster; it was selected
for this particular access pattern.

#### Question: How did you verify correctness after optimization?

I compared patient and clinician API results, independently
calculated historical adherence counts in SQL, verified
pagination and filter behavior, and ran automated regression
and authenticated security tests.

The optimization preserved the expected results and access
restrictions.

#### Question: What trade-offs did you consider?

The additional index increased database storage by approximately
7.5% and introduces maintenance overhead during writes.

This was accepted because it reduced an important read workflow
from approximately 50 seconds to tens of milliseconds.

The adherence query required no new index.

#### Question: Does this establish production-scale performance?

No. These measurements demonstrate improvements on a full-scale
synthetic dataset in a local environment.

Production validation would additionally require repeated
benchmarks, concurrent users, network latency measurements,
write-heavy workloads and cloud resource monitoring.

## Frontend production build and optimization opportunities

### Production build verification — December 7, 2026

The integrated React application completed its Vite production
build successfully.

| Build metric | Recorded result |
|---|---:|
| Vite version | 8.4.1 |
| Transformed modules | 2,865 |
| Build duration | 1.65 seconds |
| JavaScript bundle | 915.98 KB |
| JavaScript bundle, gzip | 258.81 KB |
| CSS bundle | 121.31 KB |
| CSS bundle, gzip | 21.48 KB |
| Largest recorded image asset | 1,805.61 KB |

These measurements describe the recorded local build and are
not deployed application response-time measurements.

### Non-blocking bundle-size warning

Vite reported that a generated JavaScript chunk exceeded its
500 KB warning threshold.

The warning did not prevent compilation or production build
completion. It identifies an opportunity to improve initial
application loading, particularly on slower network connections.

The actual impact on deployed application loading time has
not yet been measured.

### Design trade-off

The current implementation prioritizes functional completeness,
database query performance, access-control enforcement and
integration stability for the project submission.

Frontend bundle optimization is deferred rather than introducing
late architectural changes into the verified application.

### Future optimization opportunities

- Route-based code splitting for patient and clinician workspaces.
- Lazy loading of non-critical components and charting modules.
- Compression and modern image formats such as WebP.
- Review of shared dependencies and generated bundle composition.
- Measurement of deployed initial load and navigation performance.

These improvements should be evaluated using measured before
and after results rather than assuming a performance gain.

### Presentation takeaway

Successful production build with a non-blocking bundle-size
warning. Future optimization includes code splitting, lazy
loading and image compression.
