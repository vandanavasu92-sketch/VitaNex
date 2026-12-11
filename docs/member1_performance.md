# Member 1 Phase 7: database performance

Historical local experiment log. Interim conclusions below describe the stage at which they were recorded; final selection and Neon validation are summarized at the end.

## Prepared evidence

- Exact row counts, table bytes, index bytes and total bytes for every public
  table in the source and disposable clone.
- Ten current API/worker query shapes with their source-file provenance.
- Patient and clinician query plans executed under the corresponding RLS role
  and identity context.
- Current-index, removed-index, single-column, composite and partial-index
  comparisons inside transactions that are always rolled back.
- One warm-up plus seven measured `EXPLAIN ANALYZE (BUFFERS)` executions,
  including planning time, execution time, buffer use, scan types and indexes.
- Constant-memory result fingerprints that verify index variants return the
  same multiset of values and IDs.
- Separate write-cost, mixed-status, concurrent-client, RLS and local API
  experiments, plus an offline HTML report.

## Execution order

1. Complete integration and run all regression/security tests.
2. Stop local API and workers and disconnect other database clients.
3. Create a fresh disposable performance clone.
4. Run the consolidated suite described in `tests/performance/README.md`.
5. Review query plans and repeat noisy experiments before drawing conclusions.
6. Select permanent index changes only from measured results.

## Boundaries

- Never run these local experiments against Neon, production or real patient data. The separate read-only Neon runner is restricted to an approved temporary synthetic branch.
- Candidate indexes are experiments, not database migrations.
- Scratch-table write tests do not reproduce application triggers or RLS.
- Concurrent Docker/psql timings include client-process startup cost.
- API latency and database execution time must be reported separately.
- Do not commit raw results, tokens, passwords or database dumps.
#### Representative Notification Workload Preparation

The original synthetic dataset contained 12,600 notifications, all in the PENDING state. This distribution was insufficient for evaluating patient and clinician inbox queries that retrieve SENT and READ notifications.

A reproducible fixture preparation script, `tests/performance/04_prepare_benchmark_fixtures.sql`, was introduced to establish a controlled workload distribution:

- PENDING: 20% (2,520 records)
- SENT: 20% (2,520 records)
- READ: 60% (7,560 records)

Notification records transition from PENDING to SENT and subsequently from SENT to READ, with consistent delivery and read timestamps.

Existing database constraints, source-validation triggers and RLS policies remain enabled. Fixture preparation is restricted to the disposable performance database and uses an administrative database connection.

The distribution represents a controlled synthetic experimental workload rather than observed production behavior.

Planner statistics are refreshed after fixture preparation to support consistent query execution plan comparisons.

For the overdue follow-up benchmark (PERF-17), patient ID 4 was selected because the existing synthetic dataset contains a qualifying overdue follow-up. No additional follow-up records are required.

#### Fixture Preparation Results

The notification fixture preparation script executed successfully.

- PENDING to SENT transitions: 10,080 records.
- SENT to READ transitions: 7,560 records.
- Final notification count: 12,600 records.
- All transaction validation checks passed.
- Notification planner statistics were refreshed successfully.

| Benchmark | PENDING | SENT | READ | Expected inbox rows |
|---|---:|---:|---:|---:|
| PERF-03: Patient 1 | 4 | 4 | 6 | 10 |
| PERF-04: Clinician 1 | 19 | 20 | 51 | 71 |

No notification records were inserted or deleted. Existing constraints and source-validation triggers remained enabled throughout fixture preparation. All modifications were restricted to the disposable performance database.
### Targeted Index Performance Validation

**Evidence directory:** `performance_results/20261208T002544972335Z`

Three representative benchmark scenarios were executed following synthetic fixture preparation and correction of the overdue follow-up benchmark identity.

A total of 13 index configurations were evaluated, with seven measured executions per configuration. All configurations passed result-equivalence validation.

#### Median Execution Time Comparison

All measurements are in milliseconds.

| Benchmark | Current | Without Selected Index | Single | Composite | Partial | Maximum Improvement |
|---|---:|---:|---:|---:|---:|---:|
| PERF-03 | 3.058 | N/A | 0.150 | 0.180 | 0.128 | 95.81% |
| PERF-04 | 13.251 | 16.493 | 9.327 | 9.379 | 9.820 | 29.61% |
| PERF-17 | 0.382 | N/A | 0.218 | 0.197 | 0.184 | 51.83% |

#### Result Consistency

- PERF-03 returned 10 notification records.
- PERF-04 returned 71 notification records.
- PERF-17 returned one overdue follow-up record.
- All 13 configurations produced equivalent results.

#### Preliminary Findings

Candidate indexes reduced sequential scanning and shared-buffer accesses. Partial indexes achieved the lowest median execution times for patient notifications and overdue follow-ups, while a single-column index achieved the lowest median execution time for clinician notifications.

Single-column indexes also required less storage than composite and partial alternatives.

These findings represent cached synthetic database workloads. Final index selection requires evaluation across all benchmark scenarios, write overhead, concurrent workloads, application-level performance and security regression testing.

No permanent application index changes have been approved at this stage.
### Full Query and Index Performance Evaluation

**Evidence directory:** `performance_results/20261208T003050286017Z`

The complete performance benchmark suite evaluated 23 representative database query scenarios across patient, clinician and background service workloads.

#### Validation Results

- Benchmark scenarios completed: 23.
- Index configurations evaluated: 84.
- Measured repetitions per configuration: 7.
- Total measured executions: 588.
- Result-equivalence validations passed: 84/84.
- Empty-result configurations: 0.

#### Major Findings

1. Existing vital reading, device history and monitoring occurrence indexes are essential to maintaining efficient query execution.
2. Candidate notification indexes reduced patient inbox median execution time by up to 94.68%.
3. Composite alert rule indexes reduced filtered alert rule execution time by up to 98.03% and alert engine rule lookup time by up to 97.37%.
4. Patient-specific clinical review queries improved by 93.51% with a single-column index on alert ID. However, the same index caused a significant regression in clinician-wide clinical review queries.
5. Clinician monitoring adherence remained the primary measured query bottleneck, with a baseline median execution time of 3,365.139 ms. Tested index alternatives provided limited improvement.
6. Assigned-patient retrieval also showed minimal improvement through indexing alone.
7. The partial occurrence-worker index reduced median execution time by 14.33%, requiring approximately 5.98 MiB of additional index storage.

#### Conclusion

Index optimization must be evaluated across multiple workloads rather than individual query improvements. Existing indexes should be retained where they provide essential access paths. Candidate indexes must be evaluated for query performance, storage overhead, write maintenance costs and cross-workload regressions.

The measurements represent controlled local synthetic SQL workloads and do not directly establish end-to-end application response times or production deployment performance.

Further query optimization, concurrent workload evaluation, application-level measurement and security regression testing are required before permanent index changes are finalized.
### Write Performance and Index Maintenance Overhead

**Evidence:** `performance_results/20261208T003050286017Z/write.csv`

Write performance was evaluated using heap, single-column and composite index configurations. Seven repetitions were performed for each insert and update operation, resulting in 42 measured executions.

| Configuration | Insert Median (ms) | Insert Overhead | Update Median (ms) | Update Overhead |
|---|---:|---:|---:|---:|
| Heap | 16.800 | Baseline | 7.628 | Baseline |
| Single-column | 18.150 | 8.04% | 12.118 | 58.86% |
| Composite | 21.536 | 28.19% | 7.987 | 4.71% |

The experiment demonstrates the trade-off between query acceleration and index maintenance overhead. Both indexed configurations increased median insertion time compared with the heap baseline.

Update performance varied across configurations and repetitions. These results are specific to the tested workload and should not be generalized to all database operations.

Partial indexes and combined production index configurations were not evaluated in this experiment. Final index selection must consider read performance, write overhead, storage requirements and workload frequency.
### Notification Status Distribution and Index Selectivity Evaluation

**Evidence:** `performance_results/20261208T003050286017Z/mixed.csv`

The notification benchmark evaluated index effectiveness under two controlled status distributions:

- All-PENDING: 12,600 pending notifications.
- Mixed: 2,520 pending, 2,520 sent and 7,560 read notifications.

Heap, single-column, composite and partial index configurations were evaluated for patient and clinician inbox retrieval.

A total of 16 configurations and 112 measured executions were completed. All configurations satisfied the expected row-count validation.

#### Median Execution Times (ms)

| Configuration | Patient All-PENDING | Patient Mixed | Clinician All-PENDING | Clinician Mixed |
|---|---:|---:|---:|---:|
| Heap | 4.789 | 5.076 | 2.500 | 2.882 |
| Single-column | 4.533 | 4.977 | 2.384 | 2.930 |
| Composite | 3.802 | 3.367 | 2.826 | 3.098 |
| Partial | 3.999 | 2.915 | 3.849 | 3.647 |

#### Findings

The partial index reduced patient inbox median execution time by 42.57% under the mixed notification distribution.

For clinician inbox retrieval, the heap configuration achieved the lowest median execution time under the mixed distribution. Candidate indexes did not provide measurable median improvements in this isolated experiment.

These findings demonstrate that index effectiveness depends on data distribution, recipient selectivity and query structure.

#### Limitations

The experiment uses temporary scratch tables and does not reproduce application RLS policies, joins, constraints or existing index configurations.

It evaluates read performance across different notification status distributions rather than simultaneous read/write workloads. Consequently, the results supplement but do not replace application-representative performance measurements.

No permanent database changes were made.
### Notification Distribution Sensitivity Analysis

Eight deterministic notification status distributions were evaluated across patient and clinician recipients, three recipient-volume categories, and four index configurations.

The experiment completed 192 configurations with seven measured repetitions per configuration, producing 1,344 execution plans. Returned row counts were consistent across index alternatives, and the expected global status distributions were achieved.

PostgreSQL selected sequential scans followed by sorting and limiting in every measured execution plan, including configurations where candidate indexes were available. Consequently, observed timing differences cannot be attributed to index utilization.

The partial composite indexes occupied 416–696 KiB in the scratch-table experiments, while full composite indexes required approximately 776–920 KiB.

A limitation of the recipient-selection methodology was that the selected low- and medium-volume patients both contained one notification. The experiment also used temporary tables without the complete application constraints, relationships and RLS policies.

These findings demonstrate the importance of cost-based query planning, data distribution and workload-dependent index selection. No permanent notification indexes were approved based solely on this experiment.

Evidence:
- notification_sensitivity_read.csv
- notification_sensitivity_plans.json

### Extended Notification Index Sensitivity Analysis

**Objective**

Evaluate notification index effectiveness under changing notification status distributions and recipient volumes, including the associated write-maintenance overhead.

**Experimental Methodology**

- Eight notification status distributions.
- Three recipient volumes for each recipient type.
- Patient and clinician notification queries.
- Heap, single-column, composite and partial index configurations.
- Seven measured executions per configuration.
- 192 read configurations and 1,344 measured read executions.
- 24 write configurations and 168 measured write executions.
- Write batches of 1,000 records.
- Representative write distribution: 20% PENDING, 20% SENT and 60% READ.

**Experimental Refinement**

The initial sensitivity experiment exhibited sequential scans across all index configurations. The methodology was refined to use clean scratch tables, distinct recipient volumes and explicit index validation. The corrected read experiment reported index utilization across all indexed configurations.

**Results**

| Metric | Patient | Clinician |
|---|---:|---:|
| Heap read median (ms) | 2.109 | 1.901 |
| Partial index read median (ms) | 0.0525 | 0.1195 |
| Read execution time reduction | 97.51% | 93.71% |
| Heap insertion median (ms) | 2.477 | 0.594 |
| Partial index insertion median (ms) | 2.388 | 2.125 |
| Heap PENDING-to-SENT median (ms) | 4.994 | 4.649 |
| Partial index PENDING-to-SENT median (ms) | 7.334 | 7.434 |
| Heap SENT-to-READ median (ms) | 4.888 | 8.071 |
| Partial index SENT-to-READ median (ms) | 9.221 | 10.513 |

**Conclusion**

Partial indexes demonstrated the strongest overall read performance across the tested notification distributions. Status transitions introduced additional index-maintenance costs, but the absolute overhead remained small for batches of 1,000 records.

Both partial indexes are shortlisted for final combined performance validation. Permanent schema changes are deferred until application-query performance and correctness have been verified.

**Limitations**

The experiments used isolated scratch tables and did not measure complete application transactions, combined index-maintenance costs, API latency or RLS overhead. Write testing used one representative notification distribution. Seven samples provide limited information about tail latency; the reported p95 equals the maximum observed execution time.

**Evidence Directory**

`performance_results/20261208T003050286017Z/notification_validated/`

- `notification_sensitivity_read.csv`
- `notification_sensitivity_plans.json`
- `notification_sensitivity_write.csv`
### Final selection and cloud validation (December 8, 2026)
The combined local workload selected the two delivered-notification partial indexes, the alert-rule plan index, the open-follow-up partial index and the role-specific occurrence RLS policy (R1). The four indexes and R1 were approved and integrated in PR 25. Existing vital, device and occurrence indexes were retained. The combined local workload improved 17/23 cases with equivalent results; the optimized backend regression passed 137/137 checks. The separate targeted Neon experiment improved 8/8 cases, with all eight fingerprints matching and all four new indexes appearing in optimized plans. Patient and clinician notification reductions were 93.37% and 37.91%; overdue follow-ups improved 44.51%. Relation storage increased 1.172 MiB (about 0.17%). These are SQL execution results, not API latency or a comprehensive cloud security test. See `docs/phase7_performance_report.md` for the full final results, limitations and evidence references. Earlier pending-selection statements in this log are historical, not outstanding approval requirements.

## December 10, 2026 — final execution update

This update supplements, rather than replaces, the December 8 experiments. The latest Neon experiment isolates the four selected indexes with R1 unchanged; the earlier combined experiment changed both indexes and RLS. No new RLS or trigger changes were made for the latest tests.

### Local loading and scale

The initial final loading run reported 207 configurations (23 queries × 3 scales × 3 index stages), 1,449 measured executions and equivalent results. These totals are from the earlier execution output; the full original plan archive is not available in this update. The subsequent loading/recovery evidence is separate. The supplied `loading.csv` contains the following wall-clock loader times (seconds); the two full-scale retained/original entries are reused from the prior run.

| Patients | Constraint-retained | Original | Optimized | Vital readings |
|---:|---:|---:|---:|---:|
| 750 | 71.648 | 42.871 | 42.342 | 296,749 |
| 1500 | 183.512 | 86.729 | 83.681 | 595,067 |
| 3000 | 643.517 | 212.740 | 170.248 | 1,175,055 |

Constraint-retained is not an index-free heap. The full-scale retained configuration had 49 indexes, original 53, optimized 57 (local; not Neon counts). The unusually slow clinical loading in the retained stage needs investigation; do not attribute the entire difference to indexes. Generation and ANALYZE are separate from loader wall time. The earlier independent full-scale loading run reported optimized loader wall time 200.652 s (core SQL 192.391 s, clinical SQL 4.988 s); the subsequent optimized run above is a different execution. Smaller scales in the earlier run were subsets, not independent full generation runs.

Recovery archive `vitanex_recovery_e253215975.zip` confirms all seven expected recovery groups completed.

| Patients | Total rows | Database MiB | Indexes |
|---:|---:|---:|---:|
| 750 | 918,941 | 187.266 | 57 |
| 1500 | 1,843,603 | 364.399 | 57 |
| 3000 | 3,637,572 | 707.602 | 57 |

Scratch vital write medians (ms):

| Variant | Insert | Update |
|---|---:|---:|
| heap | 7.389 | 5.995 |
| single | 15.077 | 8.62 |
| composite | 20.726 | 7.058 |

Adherence query alternatives (Q0 current vs Q1 candidate, ms):

| Scenario | Q0 | Q1 |
|---|---:|---:|
| PERF-10_all_vitals | 1496.975 | 1337.681 |
| PERF-10_filtered_vital | 449.115 | 437.473 |
| PERF-06_all_vitals | 8.844 | 8.744 |
| PERF-06_filtered_vital | 1.459 | 1.041 |

Result equivalence: 20/20 configurations. Candidate query rewrites are experimental, not claimed deployed. Recovery notification sensitivity: 192 read configurations and 24 write configurations. Scratch writes omit full application constraints and triggers. The recovery manifest explicitly marks policy before/after as not run and catalog source review as manual review required.

### Neon index-only experiment

Temporary `performance-benchmark` branch; PostgreSQL 18.7; API role context, patient 274 and clinician 34. Optimized stage ran first, then only the four indexes were removed and the baseline stage executed. The owner restored the indexes; SQL Editor count returned 52 (48 during baseline). Production was not targeted. Seven measured runs per query per stage, 112 total. Both archives have matching SQL hashes, identities, occurrence policy, returned row counts and result digests for all eight cases. The baseline structural label `mixed_or_unknown` reflects the retained optimized occurrence policy.

| Query | Workload | Rows | 48 indexes ms | 52 indexes ms | Reduction % | Baseline buffer hits | Optimized buffer hits |
|---|---|---:|---:|---:|---:|---:|---:|
| PERF-03 | Patient notifications | 16 | 1.564 | 0.384 | 75.45 | 598 | 50 |
| PERF-04 | Clinician notifications | 100 | 3.635 | 2.314 | 36.34 | 1222 | 688 |
| PERF-06 | Patient adherence | 1 | 4.916 | 4.940 | -0.49 | 2987 | 2987 |
| PERF-07 | Occurrence history | 50 | 1.901 | 2.008 | -5.63 | 931 | 931 |
| PERF-10 | Clinician adherence | 1 | 344.265 | 338.687 | 1.62 | 195729 | 195729 |
| PERF-11 | Clinician alert rules | 100 | 101.843 | 40.542 | 60.19 | 49011 | 10390 |
| PERF-12 | Filtered alert rules | 1 | 12.348 | 0.323 | 97.38 | 6271 | 65 |
| PERF-17 | Overdue follow-ups | 1 | 0.181 | 0.092 | 49.17 | 23 | 3 |

Plan evidence (index names found across saved measured plans):

| Query | Baseline indexes | Optimized indexes |
|---|---|---|
| PERF-03 | alert_pkey; follow_up_pkey; monitoring_plan_pkey; monitoring_schedule_pkey; scheduled_reading_occurrence_pkey | alert_pkey; follow_up_pkey; idx_notification_patient_delivered; monitoring_plan_pkey; monitoring_schedule_pkey; scheduled_reading_occurrence_pkey |
| PERF-04 | alert_pkey; follow_up_pkey; monitoring_plan_pkey; monitoring_schedule_pkey; patient_pkey; scheduled_reading_occurrence_pkey | alert_pkey; follow_up_pkey; idx_notification_clinician_delivered; monitoring_plan_pkey; monitoring_schedule_pkey; patient_pkey; scheduled_reading_occurrence_pkey |
| PERF-06 | monitoring_schedule_pkey; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key; uq_occurrence_slot | monitoring_schedule_pkey; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key; uq_occurrence_slot |
| PERF-07 | idx_occurrence_schedule_due; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key | idx_occurrence_schedule_due; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key |
| PERF-10 | monitoring_schedule_pkey; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key; patient_pkey; uq_occurrence_slot | monitoring_schedule_pkey; monitoring_schedule_plan_id_vital_type_id_scheduled_time_key; patient_pkey; uq_occurrence_slot |
| PERF-11 | monitoring_plan_pkey; patient_pkey | idx_alert_rule_plan; patient_pkey |
| PERF-12 | monitoring_plan_pkey; patient_pkey | idx_alert_rule_plan; patient_pkey |
| PERF-17 | None reported | idx_followup_patient_open |

Six of eight queries improved; five targeted queries show substantial buffer reductions. The other three retain identical median buffer hits. All median shared reads were zero (warm-cache evidence). Clinician adherence remains the largest measured cost. These are server execution times, not API latency. Stage order, cache and variable compute are limitations.

### Exact Neon table counts and storage (after restoration)

SQL Editor results supplied by the team; MiB, rounded per table.

| Table | Rows | Table MiB | Index MiB | Total MiB |
|---|---:|---:|---:|---:|
| alert | 3,000 | 0.781 | 0.359 | 1.141 |
| alert_evidence | 4,800 | 0.711 | 0.398 | 1.109 |
| alert_rule | 7,200 | 0.742 | 0.266 | 1.008 |
| alert_status_history | 6,720 | 0.711 | 0.164 | 0.875 |
| blood_pressure_detail | 106,020 | 4.648 | 2.281 | 6.930 |
| clinical_note | 900 | 0.195 | 0.039 | 0.234 |
| clinical_review | 1,200 | 0.172 | 0.047 | 0.219 |
| clinician | 60 | 0.016 | 0.031 | 0.047 |
| device | 7,200 | 2.039 | 1.344 | 3.383 |
| device_status_history | 14,400 | 1.094 | 0.906 | 2.000 |
| follow_up | 1,200 | 0.219 | 0.109 | 0.328 |
| monitoring_plan | 3,000 | 0.352 | 0.148 | 0.500 |
| monitoring_schedule | 23,450 | 2.586 | 1.539 | 4.125 |
| notification | 12,600 | 4.367 | 2.453 | 6.820 |
| patient | 3,000 | 0.383 | 0.297 | 0.680 |
| reading_context | 945,345 | 63.789 | 57.086 | 120.875 |
| scheduled_reading_occurrence | 1,236,900 | 125.648 | 179.469 | 305.117 |
| sleep_session | 44,175 | 3.305 | 0.961 | 4.266 |
| step_aggregate | 53,010 | 3.594 | 1.148 | 4.742 |
| user_account | 3,060 | 0.453 | 0.484 | 0.938 |
| vital_reading | 1,175,055 | 115.398 | 124.359 | 239.758 |
| vital_type | 9 | 0.016 | 0.031 | 0.047 |

Exact total rows: 3,652,304. Aggregate SQL output: 22 tables, 52 indexes, table storage 331.219 MiB, index storage 373.922 MiB, total relation storage 705.141 MiB, database size 713.984 MiB. Original Neon load duration was not measured; use clearly labeled local load timings.

### Presentation and project page

- Scale: 1,175,055 vital readings and 1,236,900 scheduled occurrences; 3,000 patients.
- Index-only results: filtered alert rules 12.348 → 0.323 ms; patient notifications 1.564 → 0.384 ms; six of eight improved.
- Earlier combined local experiment: 17/23 improved; distinguish RLS from index effects.
- Retain the four selected indexes; avoid blanket indexing because of write and storage costs.
- Cite the saved plans and timings on the project page; no separate raw archive submission is explicitly required.

Evidence: `neon_baseline_results.zip`, `neon_benchmark_results.zip`, `loading.csv`, `vitanex_recovery_e253215975.zip`, and team SQL Editor outputs. Latest Neon archives were inspected for this update; no live database was accessed. Exact correspondence of every local benchmark SQL to the final integrated backend remains unverified. No additional full benchmark is recommended solely for documentation.
