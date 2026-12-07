# Data Loading and Storage Metrics

## 1. Dataset Overview

Database: vitanex_setup_validation

Environment: PostgreSQL 14.8 running locally in Docker.

All record counts were verified using exact COUNT(*) queries
within read-only transactions on December 5, 2026.

| Metric | Value |
|---|---:|
| Total public tables | 22 |
| Total records | 3,652,304 |
| Primary vital reading records | 1,175,055 |
| Patients | 3,000 |
| Clinicians | 60 |
| Registered devices | 7,200 |
| Supported vital types | 9 |
| Total database size | 635 MB |

The primary vital_reading table exceeds the one-million-record
project requirement by 175,055 records (17.51%).

## 2. Data Loading Performance

The following loading times were previously measured and
documented in query_performance_notes.md.

| Loading operation | Duration |
|---|---:|
| Core and monitoring data | 75.229 seconds |
| Clinical workflow data | 2.879 seconds |
| Combined measured loading time | 78.108 seconds |

The combined duration is the sum of the two reported loading
operations, not a separately measured end-to-end setup time.

The dataset was not reloaded during this verification.

## 3. Exact Table Record Counts

| Table | Record count |
|---|---:|
| scheduled_reading_occurrence | 1,236,900 |
| vital_reading | 1,175,055 |
| reading_context | 945,345 |
| blood_pressure_detail | 106,020 |
| step_aggregate | 53,010 |
| sleep_session | 44,175 |
| monitoring_schedule | 23,450 |
| device_status_history | 14,400 |
| notification | 12,600 |
| alert_rule | 7,200 |
| device | 7,200 |
| alert_status_history | 6,720 |
| alert_evidence | 4,800 |
| user_account | 3,060 |
| alert | 3,000 |
| patient | 3,000 |
| monitoring_plan | 3,000 |
| clinical_review | 1,200 |
| follow_up | 1,200 |
| clinical_note | 900 |
| clinician | 60 |
| vital_type | 9 |
| **Total** | **3,652,304** |

## 4. Database Storage

| Storage metric | Value |
|---|---:|
| Total database storage | 635 MB |
| Public table storage | 328 MB |
| Public index storage | 298 MB |
| Combined public relation storage | 626 MB |
| Index share of public relation storage | 47.57% |
| Non-index share of public relation storage | 52.43% |

Storage measurements use PostgreSQL size functions.
Displayed storage values are rounded by pg_size_pretty.
Storage percentages were calculated using unrounded byte values.

Public table storage includes auxiliary table storage such
as TOAST data and relation metadata where applicable.

### Largest Tables by Storage

| Table | Table storage | Index storage | Total |
|---|---:|---:|---:|
| vital_reading | 115 MB | 124 MB | 240 MB |
| scheduled_reading_occurrence | 125 MB | 105 MB | 231 MB |
| reading_context | 64 MB | 57 MB | 121 MB |

These three tables account for approximately 93% of the
overall database storage.

Individual rounded storage values may not sum exactly
to the displayed relation totals.

## 5. Design and Performance Trade-offs

- The database contains more than 3.65 million records
  across 22 relational tables.
- The primary vital reading table independently satisfies
  the one-million-record requirement.
- Indexes consume approximately 47.57% of public relation
  storage, reflecting a storage-versus-retrieval trade-off.
- Database-level query optimization results are documented
  in query_performance_notes.md.
- Authenticated patient API performance results are documented
  in patient_portal_verification.md.

## 6. Verification Scope and Limitations

- Record counts were obtained using exact COUNT(*) queries.
- Storage measurements were obtained from PostgreSQL
  database and relation size functions.
- All verification queries used read-only transactions.
- No synthetic records, tables or indexes were modified.
- Loading times were taken from existing project measurements
  and were not independently rerun.
- Storage and performance results represent the local
  synthetic database, not a hosted production deployment.
- Index write overhead and concurrent loading performance
  were not independently benchmarked.
