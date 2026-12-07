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

## 7. Final Integrated Database Verification

Verification date: December 7, 2026.

Database: vitanex_monitoring_validation

Environment: PostgreSQL 14.8 running locally in Docker.

The complete synthetic dataset was successfully loaded into
a fresh database containing the updated monitoring schema,
integrity constraints, indexes, triggers and security policies.

The existing generated CSV files were reused, including the
updated synthetic patient, clinician and user account identities.

All automated synthetic data count and relationship checks passed.

### 7.1 Final Dataset Overview

| Metric | Verified value |
|---|---:|
| Application tables | 22 |
| Total application records | 3,652,304 |
| Primary vital readings | 1,175,055 |
| Patients | 3,000 |
| Clinicians | 60 |
| User accounts | 3,060 |
| Devices | 7,200 |
| Monitoring plans | 3,000 |
| Monitoring schedules | 23,450 |
| Scheduled reading occurrences | 1,236,900 |
| Supported vital types | 9 |
| Total database size | 636 MB |

All 22 table record counts remained consistent with the
December 5 baseline documented in Section 3.

The primary vital reading table exceeds the one-million-record
requirement by 175,055 records (17.51%).

### 7.2 Loading Performance Comparison

| Loading operation | December 5 baseline | December 7 verification |
|---|---:|---:|
| Core and monitoring data | 75.229 sec | 50.143 sec |
| Clinical workflow data | 2.879 sec | 1.586 sec |
| Combined SQL loading time | 78.108 sec | 51.729 sec |
| Measured loading-stage wall time | Not recorded | 53 sec |

The latest combined SQL loading duration was approximately
33.8% lower than the earlier measurement.

The 53-second wall-clock measurement includes execution of
the core, monitoring and clinical loading scripts. It excludes
CSV generation, staging, schema installation and subsequent
database validation.

These measurements represent two observed local runs rather
than a controlled benchmark. The improvement cannot be
attributed exclusively to a particular implementation change.

### 7.3 Final Database Storage

| Storage metric | December 5 | December 7 |
|---|---:|---:|
| Total database size | 635 MB | 636 MB |
| Public table storage | 328 MB | 328 MB |
| Public index storage | 298 MB | 298 MB |
| Combined public relation storage | 626 MB | 626 MB |
| Index share of relation storage | 47.57% | 47.58% |

Storage values are rounded using PostgreSQL size functions.
The index percentage is calculated from unrounded byte values.

### 7.4 Exact Table Counts and Storage

| Table | Records | Table bytes | Index bytes | Total bytes |
|---|---:|---:|---:|---:|
| alert | 3,000 | 819,200 | 376,832 | 1,196,032 |
| alert_evidence | 4,800 | 745,472 | 417,792 | 1,163,264 |
| alert_rule | 7,200 | 778,240 | 180,224 | 958,464 |
| alert_status_history | 6,720 | 745,472 | 172,032 | 917,504 |
| blood_pressure_detail | 106,020 | 4,734,976 | 2,392,064 | 7,127,040 |
| clinical_note | 900 | 204,800 | 40,960 | 245,760 |
| clinical_review | 1,200 | 180,224 | 49,152 | 229,376 |
| clinician | 60 | 16,384 | 32,768 | 49,152 |
| device | 7,200 | 2,138,112 | 1,409,024 | 3,547,136 |
| device_status_history | 14,400 | 1,146,880 | 950,272 | 2,097,152 |
| follow_up | 1,200 | 229,376 | 49,152 | 278,528 |
| monitoring_plan | 3,000 | 368,640 | 155,648 | 524,288 |
| monitoring_schedule | 23,450 | 2,670,592 | 1,613,824 | 4,284,416 |
| notification | 12,600 | 2,277,376 | 1,015,808 | 3,293,184 |
| patient | 3,000 | 401,408 | 311,296 | 712,704 |
| reading_context | 945,345 | 66,822,144 | 59,858,944 | 126,681,088 |
| scheduled_reading_occurrence | 1,236,900 | 131,579,904 | 110,231,552 | 241,811,456 |
| sleep_session | 44,175 | 3,366,912 | 1,007,616 | 4,374,528 |
| step_aggregate | 53,010 | 3,653,632 | 1,204,224 | 4,857,856 |
| user_account | 3,060 | 466,944 | 507,904 | 974,848 |
| vital_reading | 1,175,055 | 120,840,192 | 130,400,256 | 251,240,448 |
| vital_type | 9 | 16,384 | 32,768 | 49,152 |

The three largest relations remain vital_reading,
scheduled_reading_occurrence and reading_context.

Together, they account for approximately 94.4% of public
relation storage, including indexes.

### 7.5 Vital Reading Distribution

| Vital type | Reading count | Percentage |
|---|---:|---:|
| Blood Pressure | 106,020 | 9.02% |
| Heart Rate | 824,918 | 70.20% |
| SpO2 | 34,278 | 2.92% |
| Blood Glucose | 35,002 | 2.98% |
| Body Temperature | 34,422 | 2.93% |
| Body Weight | 8,855 | 0.75% |
| Respiratory Rate | 34,375 | 2.93% |
| Steps | 53,010 | 4.51% |
| Sleep | 44,175 | 3.76% |
| **Total** | **1,175,055** | **100%** |

Individual percentages may not sum to exactly 100% due
to rounding.

The distribution reflects the configured differences in
measurement frequency across vital types.

Heart rate accounts for the largest proportion of readings,
while body weight has the smallest proportion.

### 7.6 Reading Source Distribution

| Source | Reading count | Percentage |
|---|---:|---:|
| MANUAL | 724,769 | 61.68% |
| DEVICE | 450,286 | 38.32% |
| **Total** | **1,175,055** | **100%** |

### 7.7 Cardinality and Patient-Level Variation

| Metric | Verified value |
|---|---:|
| Clinicians with assigned patients | 60 |
| Minimum patients per clinician | 50 |
| Maximum patients per clinician | 50 |
| Average patients per clinician | 50 |
| Average devices per patient | 2.4 |
| Patients with vital readings | 3,000 |
| Minimum readings per patient | 94 |
| Maximum readings per patient | 476 |
| Average readings per patient | 391.69 |
| Median readings per patient | 433 |

Clinician assignments are deliberately balanced using
round-robin allocation.

Reading counts vary across patients and vital types,
providing nonuniform data volumes for query evaluation.

### 7.8 Monitoring Adherence Distribution

| Occurrence status | Records | Percentage |
|---|---:|---:|
| COMPLETED | 1,038,997 | 84.00% |
| MISSED | 197,903 | 16.00% |
| **Total** | **1,236,900** | **100%** |

The generated historical dataset contains completed and
missed occurrences.

Pending, cancelled and late-reconciled occurrence workflows
were verified separately through integration testing.

### 7.9 Synthetic Identity Verification

| Metric | Verified value |
|---|---:|
| Total patient and clinician profiles | 3,060 |
| Unique profile email addresses | 3,060 |
| Unique account email addresses | 3,060 |
| Distinct full names | 3,022 |
| Profile-account email mismatches | 0 |
| Disabled synthetic account logins | 3,060 |
| Permanent automated identity tests | 11 passed |
| Unchanged non-identity CSV files | 10 of 10 |

Synthetic identities use deterministic Faker generation,
name-based unique email addresses and the reserved
vitanex.example domain.

Existing patient registration behavior remains unchanged.

### 7.10 Verification Scope and Limitations

- Full-scale data loading and database relationship validation
  completed successfully against the updated schema.
- Exact table counts and storage metrics were collected using
  read-only SQL queries after loading.
- All 1,175,055 bulk synthetic readings have VALID quality
  status. Other quality states were tested separately.
- Historical occurrences retain the supported legacy format
  without schedule snapshots.
- Clinician assignments are balanced rather than skewed.
- Loading measurements represent local Docker execution,
  not hosted production performance.
- Concurrent worker throughput and concurrent loading
  performance have not been independently benchmarked.
- Demonstration account activation and final integrated
  application verification are separate activities.

### 7.11 Reproducibility

The synthetic dataset can be recreated using the repository's
deterministic generators and pinned Python dependencies.

Relevant implementation and verification files:

- data/generators/core_data.py
- data/generators/synthetic_identity.py
- data/generators/generate_dataset.py
- data/loaders/load_demo_data.sql
- data/generators/clinical_demo_data.sql
- database/setup_database.sql
- setup_demo_database.py
- tests/data/test_synthetic_identity.py
- tests/database/phase2_synthetic_data_validation.sql

See phase2_synthetic_data_guide.md for generation and loading
instructions, and monitoring_implementation.md for monitoring
lifecycle, integrity and security verification.

---

## 8. Storage After Monitoring Query Optimization

**Verification date:** December 7, 2026

The storage measurements in Section 7 describe the integrated
database before the additional monitoring occurrence index.

Following full-scale API testing, a non-partial composite
B-tree index was added to support efficient scheduled
occurrence retrieval.

Index definition:

    CREATE INDEX IF NOT EXISTS idx_occurrence_schedule_due
    ON public.scheduled_reading_occurrence
    (schedule_id, due_at DESC, occurrence_id DESC);

### 8.1 Updated Storage Measurements

| Metric | Before optimization | After optimization |
|---|---:|---:|
| Total database size | 636 MB | 684 MB |
| Occurrence table index size | 105 MB | 153 MB |
| Occurrence table total size | 231 MB | 278 MB |
| Additional index size | - | 48 MB |

The experimental index occupied 50,184,192 bytes.

The observed database storage increase was approximately 7.5%.

PostgreSQL display sizes are rounded independently.

The index does not introduce additional application records
or tables. The previously verified dataset contains 22 tables
and 3,652,304 records.

### 8.2 Performance and Storage Trade-off

The additional index was accepted after the experimental
SQL execution plans and authenticated API benchmarks
demonstrated substantial improvements.

| API request | Before | After |
|---|---:|---:|
| Patient occurrences - current | 54.058 s | 57.18 ms |
| Patient occurrences - historical | 52.817 s | 22.91 ms |
| Clinician occurrences - current | 46.825 s | 41.61 ms |
| Clinician occurrences - historical | 52.196 s | 22.46 ms |

The existing partial unique occurrence index was retained
for data integrity and adherence queries.

The additional index supports complete occurrence history,
including cancelled occurrences.

### 8.3 Loading and Measurement Scope

The previously measured 51.729-second combined data-loading
duration was recorded before the additional monitoring index
was introduced.

The experimental index creation took 640.760 milliseconds
on the populated validation database.

A fresh full-scale data load with the new index present has
not been timed. The previous loading duration must therefore
not be presented as the measured loading duration of the
final indexed configuration.

Additional write-maintenance overhead was not measured.

Two synthetic demo accounts were enabled separately after
the bulk identity and disabled-account verification.

The original bulk-account verification remains a record
of the database state immediately after data loading.

See [Query Performance Notes](query_performance_notes.md)
for the complete investigation, SQL execution plans,
authenticated API benchmarks and verification limitations.
