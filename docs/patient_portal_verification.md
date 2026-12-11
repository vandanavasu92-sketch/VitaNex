# Patient Portal Implementation and Verification

## 1. Overview

The VitaNex patient portal includes the following measurement and monitoring screens:

- Vital Entry
- Vital Reading History
- Monitoring Schedule
- My Devices
- Wellness

These screens are integrated into the shared VitaNex application alongside the patient dashboard, profile, notifications and follow-ups.

The screens integrate with the FastAPI backend and PostgreSQL database using authenticated patient-specific API endpoints. Patient identity is derived from the authenticated session, with database access restricted through Row-Level Security (RLS).

## 2. Implemented Functionality

### Vital Entry

- Support for all nine vital measurement types.
- Newly registered patients can submit manual readings. Simulated device readings require an existing compatible device registered to the patient.
- Measurement-specific fields and reading contexts.
- Structured blood pressure, steps and sleep measurements.
- Numeric and raw HI/LO blood glucose readings.
- Registered device compatibility validation.
- Frontend, API and PostgreSQL validation.
- Last-five-valid-reading charts switch with the measurement. Continuous readings connect across gaps of up to seven days, blood pressure shows two series, and same-day labels include the time.
- Submission confirmation and form reset.

### Vital Reading History

- Measurement type and date range filters.
- Recorded and received timestamps.
- Reading source and measurement values.
- Detailed reading information and measurement contexts.
- Cursor-based pagination with 50 readings per page.
- Empty, loading and error states.

### Monitoring Schedule

- Current monitoring plan and assigned measurements.
- Daily, specific-day and interval-based schedules.
- Upcoming scheduled measurement information.
- Handling of missing, future and expired monitoring plans.

### My Devices

- Read-only information for devices already registered to the patient. Registration and assignment are outside the patient portal.
- Device identifiers, connection status and battery information.
- Last synchronization timestamps.
- Expandable device status history.
- Offset-based pagination with 50 events per page.
- Handling of unavailable device information and empty history.

### Wellness

- Compact Steps and Sleep summary cards.
- Expandable full-width measurement details.
- Latest daily steps and overnight sleep duration.
- Seven-day averages and daily summaries.
- Thirty-day measurement trend charts.
- Comparison with personal historical baselines.
- Complete and partial step record identification.
- Daily step aggregate deduplication.
- Overlapping sleep interval consolidation.
- Separate overnight, nap and unspecified sleep sessions.
- Expandable consolidated sleep session details.
- Missing measurement identification without zero imputation.
- Measurement-date filtering and paginated API retrieval.
- Responsive desktop and mobile layouts.
- Loading, empty, error and retry states.

Steps and sleep summaries are informational and do not generate clinical alerts.

### Dashboard Integration

- Correct display of raw HI/LO glucose readings in latest measurement cards and recent activity.
- Numeric glucose readings retain their measurement units.
- Non-numeric glucose readings are excluded from numeric trend plots.
- Shared authenticated navigation and application footer.

## 3. Functional Verification

Functional testing was performed using the isolated database `vitanex_integration_test_patient_portal`.

### Measurement and Monitoring Workflows

| Verification | Result |
|---|---|
| Patient authentication | PASS |
| All nine vital types through backend API | PASS |
| Manual blood pressure submission through UI | PASS |
| Simulated SpO2 submission through UI | PASS |
| Steps submission through UI | PASS |
| Sleep submission through UI | PASS |
| Raw glucose submission through UI | PASS |
| Invalid measurement rejection | PASS |
| Incompatible device handling | PASS |
| Reading history and details | PASS |
| Measurement and date filters | PASS |
| Forward and backward reading pagination | PASS |
| Pagination reset after filter changes | PASS |
| Monitoring plan and schedule retrieval | PASS |
| Registered device retrieval | PASS |
| Device status history retrieval | PASS |
| Forward and backward device history pagination | PASS |
| Cross-patient reading isolation | PASS |
| Cross-patient device isolation | PASS |
| Empty patient data handling | PASS |

Reading history pagination was initially verified with 120 records across three pages. Subsequent valid measurement submissions increased the total to 123 records.

Device history pagination was verified with 120 events across three pages.

Database verification at that testing milestone confirmed 123 readings for Patient 1 and zero readings for Patient 2. Invalid measurement submission did not increase the reading count.

Subsequent glucose integration testing included raw HI/LO and numeric glucose submissions.

### Integrated Application Verification

| Verification | Result |
|---|---|
| Shared patient application shell | PASS |
| Authenticated patient navigation | PASS |
| Integrated Vital Entry | PASS |
| Integrated Vital Reading History | PASS |
| Integrated Monitoring Schedule | PASS |
| Integrated My Devices | PASS |
| Integrated Wellness navigation | PASS |
| Raw HI glucose dashboard display | PASS |
| Raw LO glucose dashboard display | PASS |
| Numeric glucose dashboard display | PASS |
| Numeric glucose trend visualization | PASS |

### Wellness API Verification

| Verification | Result |
|---|---|
| Steps measurement-date filtering | PASS |
| Sleep measurement-date filtering | PASS |
| Inclusive start-date boundary | PASS |
| Exclusive end-date boundary | PASS |
| Invalid date range rejection | PASS |
| Unsupported vital type filter rejection | PASS |
| Cursor-based pagination | PASS |
| Existing blood pressure history retrieval | PASS |
| Cross-patient Steps isolation | PASS |
| Cross-patient Sleep isolation | PASS |

### Wellness Functional Verification

| Verification | Result |
|---|---|
| Latest daily steps selection | PASS |
| Complete aggregate preference | PASS |
| Seven-day steps average | PASS |
| Overnight sleep duration calculation | PASS |
| Overlapping sleep interval consolidation | PASS |
| Seven-day sleep average | PASS |
| Monthly trend visualization | PASS |
| Missing-day identification | PASS |
| Insufficient baseline data handling | PASS |
| Default collapsed summary cards | PASS |
| Full-width Steps details | PASS |
| Full-width Sleep details | PASS |
| Single expanded details panel | PASS |
| Expandable sleep session details | PASS |
| Empty patient Wellness state | PASS |
| Patient isolation after account switching | PASS |
| Network failure handling | PASS |
| Successful retry after network restoration | PASS |

### Wellness Verification Example

The synthetic test patient contained two step aggregates for December 4, 2026:

| Aggregate | Steps | Completeness |
|---|---:|---|
| First aggregate | 6,500 | Partial |
| Second aggregate | 7,500 | Complete |

The Wellness page displayed 7,500 steps rather than adding the two daily aggregates.

The same patient contained two overlapping overnight sleep records:

| Session | Start (UTC) | End (UTC) |
|---|---|---|
| First | Dec 4, 04:00 | Dec 4, 12:00 |
| Second | Dec 4, 06:36 | Dec 4, 14:06 |

The combined non-overlapping duration was approximately 607 minutes, displayed as 10 hr 7 min.

Directly adding both recorded durations would have produced 930 minutes and double-counted the overlapping period.

Patient 2 displayed no recorded Steps or Sleep measurements, confirming isolation in the tested account-switching scenario.

### Responsive Layout Verification

Browser device emulation was used to inspect patient portal layouts at desktop and mobile viewport sizes.

The measurement and monitoring screens were inspected at 390 × 844 and selected screens at 320 × 568.

The final redesigned Wellness page was verified at desktop size and 320 × 568, including:

- Vertically stacked summary cards.
- Expandable measurement details.
- Responsive charts.
- Readable daily summaries.
- Stacked average and baseline sections.
- Expandable sleep session details.
- Visible close controls.
- No visible horizontal page overflow.

Physical mobile devices were not used during this verification.

## 4. Automated Regression Testing

### Backend Regression

| Test category | Passed |
|---|---:|
| Clinical schema validation | 5/5 |
| Vital reading schema validation | 10/10 |
| Patient API authentication | 1/1 |
| Patient device access | 3/3 |
| Patient monitoring access | 4/4 |
| Total | 23/23 |

The original targeted regression completed in 0.041 seconds.

The same 23 tests were rerun successfully following Wellness integration on December 6, 2026, in 0.038 seconds.

### Wellness Unit Tests

| Test category | Result |
|---|---|
| UTC reporting windows | PASS |
| Complete aggregate preference | PASS |
| Latest complete aggregate selection | PASS |
| Zero steps and invalid reading handling | PASS |
| Partial and missing day exclusion from averages | PASS |
| Overnight sleep overlap consolidation | PASS |
| Nap separation from nightly averages | PASS |
| Cross-category overlap and duplicate removal | PASS |
| Reporting boundary overlap handling | PASS |
| Missing measurement handling | PASS |
| Zero baseline percentage handling | PASS |

All 11 Wellness unit tests passed.

Final execution time: 154.68 ms.

### Combined Targeted Regression Results

| Test suite | Passed | Failed |
|---|---:|---:|
| Backend regression | 23 | 0 |
| Wellness unit tests | 11 | 0 |
| Total | 34 | 0 |

### Reproduction Commands

Run from the repository root:

```bash
node --test tests/frontend/wellness.test.mjs
```

```bash
DB_NAME=vitanex_integration_test_patient_portal python -m unittest -v \
  tests/backend/test_clinical_schemas.py \
  tests/backend/test_vital_schemas.py \
  tests/backend/test_patient_api_auth.py \
  tests/backend/test_patient_device_access.py \
  tests/backend/test_patient_monitoring_access.py
```

The backend command uses the designated local integration database configuration. Credentials must be configured privately.

The complete application integration suite is documented separately in `patient_portal_integration.md`. That full suite was not rerun as part of the December 6 targeted regression.

## 5. Frontend Production Build

### Initial Patient Component Build

The patient components were initially compiled using a temporary React and Vite application.

| Metric | Result |
|---|---:|
| Vite version | 6.4.6 |
| Modules transformed | 27 |
| Build time | 574 ms |
| HTML bundle | 0.43 kB |
| CSS bundle | 10.31 kB |
| JavaScript bundle | 184.79 kB |
| Total bundle size | 195.53 kB |
| Total gzip size | 60.47 kB |
| Build errors | 0 |

These results represent the initial patient portal test application, not the complete VitaNex application.

### Integrated Application Build

The complete application was successfully built after Wellness integration and responsive layout refinement on December 6, 2026.

| Metric | Result |
|---|---:|
| Vite version | 8.4.1 |
| Modules transformed | 2,839 |
| Build time | 492 ms |
| HTML bundle | 0.40 kB |
| CSS bundle | 62.70 kB |
| CSS gzip size | 11.98 kB |
| JavaScript bundle | 793.90 kB |
| JavaScript gzip size | 230.60 kB |
| Build errors | 0 |

The existing JavaScript chunk-size warning remains non-blocking.

Build reproduction:

```bash
cd frontend
npm run build
```

Backend syntax and tracked-file whitespace validation also passed.

## 6. Patient API Performance

### Benchmark Environment

- PostgreSQL 14.8 running locally in Docker.
- FastAPI TestClient.
- Authenticated synthetic patient with RLS-enabled access.
- Dedicated cloned performance testing database.
- Database: `vitanex_patient_performance_test`.
- Original dataset size: 635 MB.
- Total vital readings: 1,175,055.
- Benchmark patient: 2010.
- Benchmark patient vital readings: 476.
- Reading history page size: 50.
- Five warm-up requests per operation.
- Thirty measured requests per operation.
- Eight API operations.
- Total measured requests: 240.
- Sequential request execution.

The original validated synthetic database was preserved.

A temporary benchmark account was enabled only in the cloned performance database.

### API Response Times

All timings are in milliseconds.

| API operation | Mean | Median | P95 | Maximum |
|---|---:|---:|---:|---:|
| Vital catalog | 10.681 | 10.596 | 11.426 | 11.582 |
| Vital history - page 1 | 13.919 | 13.818 | 14.806 | 16.849 |
| Vital history - page 2 | 13.820 | 13.583 | 15.196 | 17.358 |
| Vital reading details | 11.770 | 11.539 | 13.178 | 14.307 |
| Monitoring plan | 10.989 | 10.846 | 11.972 | 12.140 |
| Monitoring schedules | 11.586 | 11.540 | 12.562 | 12.704 |
| Patient devices | 10.983 | 10.957 | 11.844 | 11.914 |
| Device status history | 11.628 | 11.544 | 13.008 | 14.995 |

### Key Findings

- The synthetic database exceeds one million vital readings.
- All 240 measured API requests completed successfully.
- All eight operations achieved mean response times below 14 ms.
- All measured requests completed within 18 ms.
- First-page and second-page cursor-based history retrieval demonstrated similar response times.
- Authenticated patient access was maintained throughout testing.

These API measurements complement the database-level index and query performance results documented in `query_performance_notes.md`.

The benchmark predates the Wellness API changes. Dedicated Wellness retrieval and aggregation performance has not yet been measured against the full synthetic dataset.

Synthetic data generation, table cardinalities, loading duration and storage measurements are documented separately in `data_loading_metrics.md`.

## 7. Security Verification

- Patient endpoints require authentication.
- Patient identity is derived from the authenticated session.
- Patients cannot retrieve another patient's vital readings in the tested scenarios.
- Patients cannot retrieve another patient's device history in the tested scenarios.
- Incompatible and unauthorized devices are rejected.
- Invalid measurement submissions are rejected.
- Wellness retrieval uses authenticated patient-specific endpoints.
- Patient account switching does not expose previous patient Wellness measurements in the tested scenario.
- Functional and performance testing used isolated databases.
- Test credentials are not stored in the repository.

## 8. Wellness Design Decisions and Trade-offs

| Design decision | Alternative considered | Rationale |
|---|---|---|
| Compact expandable summary cards | Display all details immediately | Reduces information overload and preserves the original mockup layout. |
| Prefer the latest complete daily step aggregate | Sum all daily step records | Avoids double counting cumulative daily measurements. |
| Merge overlapping sleep intervals | Sum individual session durations | Prevents double counting overlapping sleep periods. |
| Separate naps from overnight sleep | Combine all sleep measurements | Preserves the meaning of nightly sleep averages. |
| Preserve missing measurements as null | Replace missing measurements with zero | Distinguishes unavailable data from genuine zero activity. |
| UTC reporting dates | Browser-local date boundaries | Provides consistent reporting boundaries with the current synthetic data and scheduling conventions. |
| Previous 30-day personal baseline excluding the current seven days | Compare against a fixed population threshold | Supports informational comparison with the patient's historical activity. |
| Retrieve all valid sleep history through paginated requests | Restrict retrieval to the reporting window | Preserves overlapping intervals that may cross reporting boundaries. |

Steps retrieval is limited to the 37-day period required for the current weekly summary and historical baseline.

Weekly step averages include complete daily aggregates only. Partial records remain visible but are excluded from average calculations.

Sleep intervals are consolidated with overnight sessions taking precedence over naps and unspecified sessions when categories overlap. Consolidated intervals are attributed to their ending UTC date.

These aggregation rules affect the Wellness presentation only. Original measurement records remain unchanged in the database.

## 9. Limitations and Remaining Work

- Performance measurements represent one synthetic patient and sequential local requests.
- External network latency, browser rendering time and concurrent-user workloads were not measured.
- Dedicated Wellness performance testing remains pending.
- Retrieving complete sleep history may increase API requests and client-side processing as patient history grows.
- The latest displayed Steps value is limited to the retrieved reporting window, whereas Sleep retrieval covers all available history.
- Daily step deduplication assumes that step aggregates represent cumulative daily totals rather than independent additive activity segments.
- The database does not currently enforce per-day step uniqueness or non-overlapping sleep intervals; Wellness consolidates records for presentation.
- The December 11 release checks UTC activity dates and actual elapsed sleep duration. This historical report predates those checks.
- The complete application integration suite has not been rerun following the latest Wellness changes.
- The existing JavaScript chunk-size warning remains a candidate for later optimization.
- Hosted application performance remains unverified.
- Physical mobile-device testing remains outside the current verification.
- This historical targeted run exercised all nine vitals through the API. The separate December 11 release included manual UI validation across all nine.
- Network failure and retry recovery were verified for Wellness; equivalent recovery testing across all patient screens remains incomplete.
- Device readings are simulated; physical wearable integration is outside the implemented scope.
- Clinician workflow integration and final application-wide verification remain separate ongoing activities.

## Measurement validation release — December 11, 2026

PR #37 merged at `71875d3`. The production Neon migration committed before both Render services deployed that revision. The [live frontend](https://vitanex-h2ze.onrender.com) and [backend](https://vitanex-api.onrender.com/health) passed release verification. The [reading contract](monitoring_api_reference.md#post-patientsmevitals) lists the nine supported input ranges. These are academic application limits and confer no clinical validation.

The UI displays and checks the limits before submission. FastAPI independently checks the request body, precision and timestamp semantics for both MANUAL and DEVICE ingestion. PostgreSQL checks the stored values and structured details. The transactional migration updates two CHECK constraints and the three structured validators, retains the seven existing deferred triggers, and leaves the two constraints enforced for new and updated rows with `NOT VALID` catalog status. It does not rewrite or validate historical rows. PostgreSQL applies existing numeric casts before constraint evaluation, so the API enforces input precision separately.

For an approved upgrade, confirm the database identity, recovery point and current definitions, then run the [compatibility audit](../database/audits/vital_measurement_compatibility.sql) in a secure operator session. Apply the [additive validation migration](../database/migrations/vital_measurement_validation.sql) to the intended existing database, with error-stop enabled and the migration's short lock timeout intact. Review any exception before proceeding. Confirm the new definitions, triggers, unchanged `NOT VALID` state and read-only audit results before deploying the associated backend/frontend. The ordered fresh setup already includes this migration.

The release's local manual checks covered all nine vital types. The live UI rejected 500 bpm before submission. A 78 bpm simulated smartwatch reading saved and completed clinical evaluation on its first attempt without qualifying evidence or clinical notification. The database release audit found no persisted 500 bpm reading for that patient in the verification window. The SQL checks completed and rolled back. A malformed explanatory psql echo in the private launcher did not affect the rule replay or later queries.

### Production snapshot — December 11, 2026, 22:27 UTC

These counts describe the database at one audit snapshot. Historical synthetic export and performance counts remain in [Data Loading and Storage Metrics](data_loading_metrics.md) and the [canonical performance report](phase7_performance_report.md).

| Measurement | Readings |
| --- | ---: |
| Blood Pressure | 106,195 |
| Heart Rate | 829,176 |
| SpO₂ | 34,447 |
| Blood Glucose | 35,186 |
| Body Temperature | 34,526 |
| Body Weight | 8,899 |
| Respiratory Rate | 34,559 |
| Steps | 53,178 |
| Sleep | 44,211 |
| **Total** | **1,180,377** |

| Application schema | Tables | Indexes |
| --- | ---: | ---: |
| `public` | 22 | 52 |
| `simulation` | 4 | 5 |
| `reading_evaluation` | 1 | 3 |
| **Total** | **27** | **60** |

The audit found zero measurement compatibility violations and zero incompatible absolute clinical thresholds. The 44 archived legacy RLS policies matched their baseline and three additional evaluator policies were observed. The comparison also matched the archived 52 public indexes and nine selected functions. Complete historical metadata for all grants, newer objects, and role attributes was unavailable. There were seven completed evaluation jobs, all on their first attempt, and zero pending jobs or persisted claims.

The [verification guide](../tests/INTEGRATION_README.md#final-measurement-validation-regression--december-11-2026) gives the final regression commands and distinguishes them from earlier local test runs.
