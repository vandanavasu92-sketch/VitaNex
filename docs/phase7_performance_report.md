# VitaNex — Phase 7 performance and scalability report

**Status:** Local evaluation, backend regression and targeted Neon SQL validation completed. Four indexes and R1 approved and integrated into main (PR 25); team reported application to the deployment database. Full hosted application verification is separate.

## 1. Objective and methodology
Evaluate actual application SQL under patient, clinician and service roles on local synthetic PostgreSQL. Compare existing schema with candidate indexes and role-specific occurrence authorization. Seven measured runs per configuration; median execution time from EXPLAIN ANALYZE, with buffers and JSON plans retained locally. Results are not API latency or cloud capacity measurements. The query catalog uses fixed synthetic identities and date parameters; refresh it when application SQL changes.

## 2. Individual index investigation
Existing detailed experiments are retained in `docs/member1_performance.md` and `docs/query_performance_notes.md`. Notification sensitivity testing initially produced sequential scans even with candidates present; refined scratch-table experiments used distinct recipient volumes and explicit index validation. The refined patient and clinician partial-index read medians were 0.0525 and 0.1195 ms versus heap 2.109 and 1.901 ms. Write transitions incurred additional overhead. Existing vital, occurrence and device indexes were retained rather than adding overlapping candidates. The combined workload, not an isolated fastest timing, governs selection.

Selected additions:

```sql
CREATE INDEX idx_notification_patient_delivered ON public.notification (recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_notification_clinician_delivered ON public.notification (recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_alert_rule_plan ON public.alert_rule (plan_id);
CREATE INDEX idx_followup_patient_open ON public.follow_up (patient_id, due_at DESC, followup_id DESC) WHERE status='OPEN';
```

## 3. Authorization bottleneck
R0 uses nested ownership and visibility helpers. R1 branches by active role and uses the existing ownership and identity/assignment helpers. R2 consolidates ownership and authorization; R3 uses set-based schedule authorization. No grants or function definitions are changed by R1.

| Role / filter | R0 ms | R1 ms | R2 ms | R3 ms |
|---|---:|---:|---:|---:|
| patient / all | 34.737 | 11.197 | 26.215 | 3556.689 |
| patient / vital 1 | 2.608 | 1.475 | 2.500 | 3536.611 |
| clinician / all | 3786.789 | 1365.674 | 1552.107 | 3278.451 |
| clinician / vital 1 | 475.573 | 451.137 | 483.113 | 3153.918 |

R1 was selected; R2 generally slower, R3 severely regressed patient queries. 336 measured executions, equivalent adherence results, 43,280 isolation probes passed (owned rows, representative foreign rows per schedule/status, missing/nonexistent/conflicting identities). Catalog unchanged after experimental rollback. R1 was subsequently approved and integrated.

## 4. Combined workload (23 queries)
322 measured executions; all results equivalent, no empty baseline. Catalog unchanged after experiment. Table and index total increased from 738,508,800 to 739,524,608 bytes (+1,015,808 bytes).

| Query | Application source | Baseline ms | Combined ms | Change % | Combined indexes used |
|---|---|---:|---:|---:|---|
| PERF-01 | `backend/api/vitals.py::fetch_vital_history` | 6.688 | 3.754 | 43.87 | blood_pressure_detail_pkey; ix_vital_reading_patient_history; sleep_session_pkey; step_aggregate_pkey; uq_vital_reading_id_type |
| PERF-02 | `backend/api/devices.py::status-history` | 0.418 | 0.329 | 21.29 | ix_device_status_history_device_time |
| PERF-03 | `backend/api/clinical_workflows.py::patient_notifications` | 4.191 | 0.179 | 95.73 | idx_notification_patient_delivered |
| PERF-04 | `backend/api/clinical_workflows.py::list_notifications (clinician)` | 12.110 | 8.652 | 28.55 | idx_notification_clinician_delivered; patient_pkey |
| PERF-05 | `backend/api/dashboard.py::patient_dashboard latest readings` | 23.493 | 19.087 | 18.75 | blood_pressure_detail_pkey; ix_vital_reading_patient_history; uq_vital_reading_id_type |
| PERF-06 | `backend/services/monitoring_adherence.py::calculate_monitoring_adherence (patient)` | 39.007 | 9.627 | 75.32 | monitoring_schedule_pkey; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key; uq_occurrence_slot |
| PERF-07 | `backend/api/monitoring.py::fetch_monitoring_occurrences` | 14.644 | 4.236 | 71.07 | idx_occurrence_schedule_due; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key |
| PERF-08 | `backend/api/vitals.py::fetch_vital_history (Steps measurement dates)` | 3.748 | 2.243 | 40.15 | blood_pressure_detail_pkey; ix_vital_reading_patient_history; sleep_session_pkey; step_aggregate_pkey; uq_vital_reading_id_type |
| PERF-09 | `backend/services/occurrence_worker.py::evaluate_scheduled_occurrences (eligible read, not writes)` | 922.922 | 833.016 | 9.74 | None reported |
| PERF-10 | `backend/services/monitoring_adherence.py::calculate_monitoring_adherence (clinician)` | 3276.091 | 1376.958 | 57.97 | monitoring_schedule_pkey; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key; patient_pkey; uq_occurrence_slot |
| PERF-11 | `backend/api/clinical_workflows.py::list_alert_rules` | 514.542 | 332.721 | 35.34 | idx_alert_rule_plan; patient_pkey |
| PERF-12 | `backend/api/clinical_workflows.py::list_alert_rules` | 36.366 | 1.550 | 95.74 | idx_alert_rule_plan; patient_pkey |
| PERF-13 | `backend/api/clinical_workflows.py::_fetch_clinical_reviews` | 177.511 | 175.060 | 1.38 | alert_pkey; patient_pkey |
| PERF-14 | `backend/api/clinical_workflows.py::_fetch_clinical_reviews` | 42.690 | 47.241 | -10.66 | alert_pkey; patient_pkey |
| PERF-15 | `backend/api/clinical_workflows.py::list_patient_clinical_notes` | 0.532 | 0.899 | -68.98 | patient_pkey |
| PERF-16 | `backend/api/clinical_workflows.py::patient_follow_ups` | 0.444 | 0.552 | -24.32 | None reported |
| PERF-17 | `backend/api/clinical_workflows.py::patient_follow_ups` | 0.322 | 0.202 | 37.27 | idx_followup_patient_open |
| PERF-18 | `backend/api/clinical_workflows.py::list_alerts` | 16.229 | 14.448 | 10.97 | ux_alert_open_episode |
| PERF-19 | `backend/api/clinicians.py::get_assigned_patients` | 313.286 | 328.963 | -5.00 | None reported |
| PERF-20 | `backend/services/alert_engine.py::evaluate_recent_readings` | 0.883 | 0.642 | 27.29 | blood_pressure_detail_pkey; patient_pkey; vital_reading_pkey |
| PERF-21 | `backend/services/alert_engine.py::evaluate_recent_readings` | 1.364 | 0.066 | 95.16 | idx_alert_rule_plan; ux_one_active_monitoring_plan |
| PERF-22 | `backend/api/clinical_workflows.py::list_follow_ups` | 36.221 | 37.247 | -2.83 | idx_followup_patient_open; patient_pkey |
| PERF-23 | `backend/api/dashboard.py::_trend` | 9.961 | 10.222 | -2.62 | blood_pressure_detail_pkey; ix_vital_reading_patient_history; uq_vital_reading_id_type |

Positive change means lower latency. 17 of 23 improved. Some queries regressed; do not claim universal improvement. PERF-12 and PERF-21 use the alert-rule plan index; notification and follow-up plans can use their new partial indexes. PERF-10 improvement is consistent with reduced authorization work, not proof of an index effect. Full plan-node comparison requires the original JSON plans, which were not supplied for this report.

## 5. Fresh loading, scale and storage
Fresh SQL load: 188.88 seconds; 3652304 records.

| Patients | Query | Baseline ms | Optimized ms | Improvement % |
|---:|---|---:|---:|---:|
| 750 | PERF-01 | 3.218 | 3.212 | 0.19 |
| 750 | PERF-03 | 2.591 | 0.140 | 94.60 |
| 750 | PERF-04 | 2.048 | 0.178 | 91.31 |
| 750 | PERF-06 | 27.574 | 10.725 | 61.10 |
| 750 | PERF-09 | 218.842 | 239.705 | -9.53 |
| 750 | PERF-10 | 1135.533 | 347.971 | 69.36 |
| 750 | PERF-11 | 1533.364 | 100.243 | 93.46 |
| 750 | PERF-12 | 15.065 | 1.084 | 92.80 |
| 750 | PERF-17 | 0.653 | 0.373 | 42.88 |
| 1500 | PERF-01 | 3.692 | 3.943 | -6.80 |
| 1500 | PERF-03 | 3.011 | 0.107 | 96.45 |
| 1500 | PERF-04 | 1.866 | 0.178 | 90.46 |
| 1500 | PERF-06 | 43.157 | 9.209 | 78.66 |
| 1500 | PERF-09 | 507.653 | 485.671 | 4.33 |
| 1500 | PERF-10 | 1973.227 | 704.534 | 64.30 |
| 1500 | PERF-11 | 459.853 | 173.000 | 62.38 |
| 1500 | PERF-12 | 30.368 | 1.353 | 95.54 |
| 1500 | PERF-17 | 0.692 | 0.237 | 65.75 |
| 3000 | PERF-01 | 3.905 | 3.849 | 1.43 |
| 3000 | PERF-03 | 2.327 | 0.101 | 95.66 |
| 3000 | PERF-04 | 1.988 | 0.131 | 93.41 |
| 3000 | PERF-06 | 26.749 | 8.740 | 67.33 |
| 3000 | PERF-09 | 871.015 | 876.513 | -0.63 |
| 3000 | PERF-10 | 3467.503 | 1560.490 | 55.00 |
| 3000 | PERF-11 | 472.013 | 377.772 | 19.97 |
| 3000 | PERF-12 | 41.608 | 1.130 | 97.28 |
| 3000 | PERF-17 | 0.354 | 0.249 | 29.66 |

| Patients | Baseline MiB | Optimized MiB | Delta bytes |
|---:|---:|---:|---:|
| 750 | 173.53 | 174.16 | 655360 |
| 1500 | 333.48 | 334.13 | 679936 |
| 3000 | 710.33 | 710.70 | 385024 |

Limitations: scratch writes omit application triggers/FKs; concurrency includes client startup; zero-row notification cases are not populated retrieval; local storage is not a Neon capacity guarantee. The initial runner stopped before regression; the separate completion runner subsequently passed. R1 was subsequently approved.

Fresh generation 82.83 s; schema creation 0.92 s; optimization installation 0.39 s; core load 182.67 s; clinical load 6.22 s. SQL data load 188.88 s. Smaller scale datasets were created by deleting from clones and vacuuming, not independent fresh loads. Preparation took 815.17 s and 596.21 s for 750 and 1,500 patients.

| Patients | Vital readings | Occurrences | Total rows |
|---:|---:|---:|---:|
| 750 | 296749 | 312454 | 943199 |
| 1500 | 595067 | 627742 | 1865839 |
| 3000 | 1175055 | 1236900 | 3652304 |

### Fresh per-table storage (bytes)
| Table | Rows | Table bytes | Index bytes | Total bytes |
|---|---:|---:|---:|---:|
| alert | 3000 | 811008 | 376832 | 1187840 |
| alert_evidence | 4800 | 737280 | 417792 | 1155072 |
| alert_rule | 7200 | 770048 | 286720 | 1056768 |
| alert_status_history | 6720 | 737280 | 172032 | 909312 |
| blood_pressure_detail | 106020 | 4726784 | 2392064 | 7118848 |
| clinical_note | 900 | 204800 | 40960 | 245760 |
| clinical_review | 1200 | 172032 | 49152 | 221184 |
| clinician | 60 | 16384 | 32768 | 49152 |
| device | 7200 | 2129920 | 1409024 | 3538944 |
| device_status_history | 14400 | 1138688 | 950272 | 2088960 |
| follow_up | 1200 | 221184 | 114688 | 335872 |
| monitoring_plan | 3000 | 360448 | 155648 | 516096 |
| monitoring_schedule | 23450 | 2662400 | 1613824 | 4276224 |
| notification | 12600 | 2269184 | 1032192 | 3301376 |
| patient | 3000 | 393216 | 311296 | 704512 |
| reading_context | 945345 | 66813952 | 59858944 | 126672896 |
| scheduled_reading_occurrence | 1236900 | 131571712 | 188186624 | 319758336 |
| sleep_session | 44175 | 3358720 | 1007616 | 4366336 |
| step_aggregate | 53010 | 3645440 | 1204224 | 4849664 |
| user_account | 3060 | 458752 | 507904 | 966656 |
| vital_reading | 1175055 | 120832000 | 130400256 | 251232256 |
| vital_type | 9 | 16384 | 32768 | 49152 |

Distribution: 3,000 patients; readings per patient min 94, median 433, max 476, p95 456; top decile share 11.68%. Mild skew, not heavily skewed clinical data. Hourly/daily distributions remain in local evidence.

## 6. Write and concurrency trade-offs
| Patients | Variant | Operation | Batch rows | Median ms | P95 ms |
|---:|---|---|---:|---:|---:|
| 750 | baseline | insert | 1000 | 4.076 | 5.603 |
| 750 | baseline | update | 1000 | 12.58 | 14.053 |
| 750 | optimized | insert | 1000 | 5.043 | 11.616 |
| 750 | optimized | update | 1000 | 13.637 | 17.685 |
| 1500 | baseline | insert | 1000 | 4.36 | 6.888 |
| 1500 | baseline | update | 1000 | 12.467 | 15.296 |
| 1500 | optimized | insert | 1000 | 5.338 | 7.092 |
| 1500 | optimized | update | 1000 | 14.066 | 20.106 |
| 3000 | baseline | insert | 1000 | 3.943 | 4.64 |
| 3000 | baseline | update | 1000 | 10.513 | 16.432 |
| 3000 | optimized | insert | 1000 | 4.222 | 6.747 |
| 3000 | optimized | update | 1000 | 13.819 | 16.624 |

Scratch notification writes omit application triggers and foreign keys. Seven runs make p95 the observed maximum, not a robust tail estimate.

| Concurrent clients | Requests | Requests/sec | Median ms | P95 ms |
|---:|---:|---:|---:|---:|
| 1 | 7 | 3.37 | 290.25 | 324.86 |
| 5 | 10 | 11.69 | 389.14 | 489.98 |
| 10 | 20 | 12.52 | 763.39 | 882.34 |
| 25 | 50 | 14.57 | 1502.48 | 2425.66 |
| 50 | 100 | 14.41 | 2882.66 | 5426.77 |

Concurrency measures PERF-01 through Docker/psql startup, not production API throughput. Throughput plateaued near 25 clients in this environment.

## 7. Correctness and security
137/137 checks passed: 50 unit, 9 dataset audits, 62 schema/constraint/RLS, 7 Phase 4, 8 Phase 5, 1 notification security. The completion runner applied candidate SQL to an approved disposable template; the backend runner cloned it using CREATE DATABASE TEMPLATE. No separate catalog snapshot from inside the nested regression database was captured. The completion validation confirms clone removal and unchanged source key counts, not a full byte-for-byte source comparison. No frontend E2E or Neon validation in this run; targeted Neon validation is reported separately below. Dependency deprecation warning and expired-plan HTTP 200 observation did not fail tests.

## 8. Sustainability and engineering lessons
Full optimized local database: 745,218,851 bytes. Under a hypothetical decimal 1 GB limit this leaves 254,781,149 bytes, not a Neon capacity guarantee. Scheduled occurrences, vital readings and reading context dominate storage. Incremental worker processing, retention and archival policies, monitoring growth and scheduled maintenance are proposed next steps, not implemented claims. Failed approaches included indiscriminate indexing, set-based RLS variant R3, expensive clone/delete scale preparation and a regression database name rejected by the allowlist. The regression failure was repaired by using an approved disposable name without relaxing the allowlist.

## 9. Evidence and final integration
Keep original raw CSV/JSON plans locally; preserve existing detailed member reports. Evidence: combined comparison and validation; RLS comparison/isolation/validation; remaining_20261208T071358573164Z; completion_20261208T075841Z. Revalidate affected queries after teammate changes, refresh query catalog, verify final setup and deployed roles after future changes, and commit only after review. The reusable runner requires a current **unoptimized** local synthetic baseline; it does not reverse existing optimizations. Full scale is default; smaller scales remain optional and expensive.

## 10. Neon deployment-environment validation (December 8, 2026)

### Method and scope
A temporary isolated Neon branch of the full synthetic deployment dataset was used for both stages. The team reported 22 tables, 3,652,304 records, 48 baseline indexes and 41 RLS policies. Only the four selected indexes and R1 were reverted for the baseline and reapplied for the optimized stage; production was not modified by the benchmark. PostgreSQL 18.7, direct TLS connection with verify-full and required channel binding, API login with patient/clinician role context, patient 274 and clinician 34. Configured compute range was 0.25–2 CU, not a fixed measured capacity. Eight application SQL cases, one warm-up and seven measured EXPLAIN ANALYZE BUFFERS runs per case per stage (112 measured executions plus 16 warm-ups). Median server execution time excludes connection and network roundtrip time. Baseline and optimized runs used matching query hashes, identities, endpoint and server version. The runner used read-only transactions; schema changes were separately performed by the authorized owner on the temporary branch.

| Query | Workload | Baseline ms | Optimized ms | Reduction % | Rows | Newly selected index |
|---|---|---:|---:|---:|---:|---:|---|
| PERF-03 | Patient notifications | 1.191 | 0.079 | 93.37 | 16 | idx_notification_patient_delivered |
| PERF-04 | Clinician notifications | 2.701 | 1.677 | 37.91 | 100 | idx_notification_clinician_delivered |
| PERF-06 | Patient adherence | 7.481 | 5.158 | 31.05 | 1 | None |
| PERF-07 | Occurrence history | 2.637 | 2.011 | 23.74 | 50 | None |
| PERF-10 | Clinician adherence | 441.476 | 354.564 | 19.69 | 1 | None |
| PERF-11 | Clinician alert rules | 102.846 | 41.950 | 59.21 | 100 | idx_alert_rule_plan |
| PERF-12 | Filtered alert rules | 12.132 | 0.317 | 97.39 | 1 | idx_alert_rule_plan |
| PERF-17 | Overdue follow-ups | 0.173 | 0.096 | 44.51 | 1 | idx_followup_patient_open |

All eight cases improved and all eight result multiset fingerprints matched; no empty results. Unweighted mean of reported percentage reductions: 50.86%; maximum reduction 97.39% (38.27x speedup). All four new indexes were valid and ready, and appeared in captured optimized plans. PERF-03 and PERF-17 had no index names in baseline plans; PERF-04 retained patient_pkey; PERF-11/12 retained patient_pkey but monitoring_plan_pkey no longer appeared. PERF-06/07/10 retained the same reported index names, consistent with the earlier controlled R1 experiment. Combined cloud testing does not isolate individual causal effects. Clinician adherence remains the most expensive selected query.

| Storage metric | Baseline | Optimized |
|---|---:|---:|
| Tables | 22 | 22 |
| Indexes (team-reported baseline; four additions) | 48 | 52 |
| Table MiB | 331.219 | 331.219 |
| Index MiB | 372.750 | 373.922 |
| Total relation MiB | 703.969 | 705.141 |

Additional relation storage: 1.172 MiB (approximately 0.17%). These are PostgreSQL relation sizes, not Neon billed storage or branch quota consumption. The statistics-based estimated row counts were zero in both snapshots; they are unavailable for meaningful cardinality reporting, not evidence of empty tables. The dataset count above comes from the team's separate verification.

### Interpretation and limitations
Local combined testing improved 17/23 queries; targeted Neon testing improved 8/8. Compare within each environment, not absolute timings across different PostgreSQL versions, hardware, identities and data distributions. Fixed stage order, cache warming and autoscaling can affect timings. Index names were extracted from saved plans; complete node-level and buffer comparisons were not independently reviewed for this report. The runner checked active RLS and limited patient-table isolation probes; this is not comprehensive occurrence-policy or cloud security regression coverage. No cloud worker, write, concurrency or end-to-end API timings are established by this experiment. Schema detection is structural rather than exact DDL certification; manual index validity and policy checks supplement it. The team's separate deployment checks and hosted application verification should be reported separately.

Evidence directories (local, excluded from source control): `performance_results/neon_baseline_20261208T221747365512Z` and `performance_results/neon_optimized_20261208T222806063857Z`. Preserve measurements.csv, comparison.csv, validation.json, tables.csv and eight plan files per stage (comparison.csv is optimized only). Results in this section are transcribed from the supplied terminal outputs and validation JSON, not independently rerun. Coordinate branch cleanup after preserving evidence.
