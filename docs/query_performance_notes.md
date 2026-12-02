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
`tests/backend/clinical_query_performance.sql` against the
populated synthetic demo database. All five queries were
executed using `EXPLAIN (ANALYZE, BUFFERS)`.

### Performance Results

| Query | Rows returned | Planning time | Execution time |
|---|---:|---:|---:|
| Clinician alert dashboard | 83 | 6.650 ms | 5.418 ms |
| Patient clinical history | 6 | 3.055 ms | 3.891 ms |
| Clinician notification inbox | 126 | 0.512 ms | 13.367 ms |
| Overdue follow-ups | 515 | 0.084 ms | 0.248 ms |
| JSONB clinical notes | 900 | 0.548 ms | 4.747 ms |

### Query Plan Observations

- PostgreSQL selected sequential scans for all five clinical queries.
- The alert dashboard and patient clinical history queries used hash joins.
- All five queries used in-memory quicksort without reported disk spills.
- The notification inbox scanned 16,307 records and returned 126 matching notifications.
- The JSONB containment query matched 900 of 901 clinical notes, making a sequential scan reasonable for the observed filter selectivity.
- All five queries completed in under 14 ms of database execution time.

### Clinical Performance Limitations

- Measurements were collected using the PostgreSQL administrator role after clinical workflow and worker verification.
- Results represent individual observations on synthetic data rather than repeated benchmarks.
- No before-and-after index comparison or clinical-role RLS benchmark was performed.
- Concurrent workload performance and API response times were not measured.
- Additional indexes were not introduced because the observed execution times were satisfactory for the current dataset.
- These results do not establish production-scale performance.

## Deployment and Limitations

- Fresh setup was validated on PostgreSQL 14.8 using `vitanex_setup_validation`. The synthetic-data count and relationship checks passed, and `pg_indexes` confirmed the device-history index definition.
- Existing databases must apply the new index script separately if the index is absent.
- Cache conditions differed between observations. No repeated, concurrent, or production-scale benchmark was performed.
- No pre-index patient-RLS timing was recorded, so an RLS speedup cannot be calculated.
- Index storage and write overhead were not measured.
