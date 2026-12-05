# Patient Portal Implementation and Verification

## 1. Overview

The VitaNex patient portal provides four primary screens:

- Vital Entry
- Vital Reading History
- Monitoring Schedule
- My Devices

The screens integrate with the FastAPI backend and PostgreSQL
database using authenticated patient-specific API endpoints.
Patient identity is derived from the authenticated session,
with database access restricted through Row-Level Security (RLS).

## 2. Implemented Functionality

### Vital Entry

- Support for all nine vital measurement types.
- Manual entry and simulated device readings.
- Measurement-specific fields and reading contexts.
- Structured blood pressure, steps and sleep measurements.
- Numeric and raw HI/LO blood glucose readings.
- Registered device compatibility validation.
- Frontend and backend input validation.
- Recent SpO2 visualization.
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

- Patient-specific registered device information.
- Device identifiers, connection status and battery information.
- Last synchronization timestamps.
- Expandable device status history.
- Offset-based pagination with 50 events per page.
- Handling of unavailable device information and empty history.

## 3. Functional Verification

Functional testing was performed using the isolated database
vitanex_integration_test_patient_portal.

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

Reading history pagination was verified with 120 records
across three pages. Subsequent valid measurement submissions
increased the total to 123 records.

Device history pagination was verified with 120 events
across three pages.

Final database verification confirmed 123 readings for
Patient 1 and zero readings for Patient 2. Invalid measurement
submission did not increase the reading count.

## 4. Automated Regression Testing

| Test category | Passed |
|---|---:|
| Clinical schema validation | 5/5 |
| Vital reading schema validation | 10/10 |
| Patient API authentication | 1/1 |
| Patient device access | 3/3 |
| Patient monitoring access | 4/4 |
| Total | 23/23 |

All 23 selected automated regression tests passed.

Total execution time: 0.041 seconds.

Database-dependent regression scripts were not rerun as part
of this verification.

## 5. Frontend Production Build

The patient components were compiled using a temporary
React and Vite application.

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

These results represent the patient portal test application,
not the complete VitaNex application.

## 6. Patient API Performance

### Benchmark Environment

- PostgreSQL 14.8 running locally in Docker.
- FastAPI TestClient.
- Authenticated synthetic patient with RLS-enabled access.
- Dedicated cloned performance testing database.
- Database: vitanex_patient_performance_test.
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
A temporary benchmark account was enabled only in the
cloned performance database.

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
- First-page and second-page cursor-based history retrieval
  demonstrated similar response times.
- Authenticated patient access was maintained throughout testing.

These API measurements complement the database-level index
and query performance results documented in
query_performance_notes.md.

## 7. Security Verification

- Patient endpoints require authentication.
- Patient identity is derived from the authenticated session.
- Patients cannot retrieve another patient's vital readings.
- Patients cannot retrieve another patient's device history.
- Incompatible and unauthorized devices are rejected.
- Invalid measurement submissions are rejected.
- Functional and performance testing used isolated databases.
- Test credentials are not stored in the repository.

## 8. Limitations and Remaining Integration

- Performance measurements represent one synthetic patient
  and sequential local requests.
- External network latency, browser rendering time and
  concurrent-user workloads were not measured.
- Hosted application performance remains unverified.
- All nine vital types were tested through the API, but not
  every type was individually submitted through the integrated UI.
- Mobile responsiveness and successful retry recovery require
  additional verification.
- Device readings are simulated; physical wearable integration
  is outside the implemented scope.
- Final application shell integration and complete application
  build verification remain pending.
- Final end-to-end verification is required after integration
  with shared authentication and navigation.
