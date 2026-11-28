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

## Deployment and Limitations

- Fresh setup was validated on PostgreSQL 14.8 using `vitanex_setup_validation`. The synthetic-data count and relationship checks passed, and `pg_indexes` confirmed the device-history index definition.
- Existing databases must apply the new index script separately if the index is absent.
- Cache conditions differed between observations. No repeated, concurrent, or production-scale benchmark was performed.
- No pre-index patient-RLS timing was recorded, so an RLS speedup cannot be calculated.
- Index storage and write overhead were not measured.
