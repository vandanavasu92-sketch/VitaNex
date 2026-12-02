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
