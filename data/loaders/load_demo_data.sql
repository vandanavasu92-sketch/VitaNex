\set ON_ERROR_STOP on
\timing on

SELECT clock_timestamp() AS load_started_at \gset
BEGIN;
SET LOCAL search_path = public;
SET LOCAL timezone = 'UTC';

LOCK TABLE clinician, patient, user_account, device, device_status_history,
    monitoring_plan, monitoring_schedule, vital_reading, blood_pressure_detail,
    step_aggregate, sleep_session, reading_context, scheduled_reading_occurrence
    IN SHARE ROW EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM clinician
        UNION ALL SELECT 1 FROM patient
        UNION ALL SELECT 1 FROM user_account
        UNION ALL SELECT 1 FROM device
        UNION ALL SELECT 1 FROM device_status_history
        UNION ALL SELECT 1 FROM monitoring_plan
        UNION ALL SELECT 1 FROM monitoring_schedule
        UNION ALL SELECT 1 FROM vital_reading
        UNION ALL SELECT 1 FROM blood_pressure_detail
        UNION ALL SELECT 1 FROM step_aggregate
        UNION ALL SELECT 1 FROM sleep_session
        UNION ALL SELECT 1 FROM reading_context
        UNION ALL SELECT 1 FROM scheduled_reading_occurrence
    ) THEN
        RAISE EXCEPTION 'The demo data loader requires empty target tables. Initialize a fresh database with database/setup_database.sql.';
    END IF;
END $$;

-- Pass -v clinician_has_specialty=off for a five-column clinician CSV.
\if :{?clinician_has_specialty}
\else
\set clinician_has_specialty on
\endif
\if :clinician_has_specialty
\copy clinician (clinician_id, first_name, last_name, email, specialty, created_at) FROM 'data/generated/clinician.csv' WITH (FORMAT csv, HEADER true)
\else
\copy clinician (clinician_id, first_name, last_name, email, created_at) FROM 'data/generated/clinician.csv' WITH (FORMAT csv, HEADER true)
\endif
\copy patient (patient_id, clinician_id, first_name, last_name, date_of_birth, email, created_at) FROM 'data/generated/patient.csv' WITH (FORMAT csv, HEADER true)
\copy user_account (email, password_hash, role, patient_id, clinician_id, created_at) FROM 'data/generated/user_account.csv' WITH (FORMAT csv, HEADER true)
\copy device (device_id, patient_id, device_type, device_name, device_identifier, battery_level, registered_at) FROM 'data/generated/device.csv' WITH (FORMAT csv, HEADER true)
\copy device_status_history (device_id, event_type, occurred_at, received_at) FROM 'data/generated/device_status_history.csv' WITH (FORMAT csv, HEADER true)

-- The latest-event trigger sees the entire COPY batch. Preserve the last
-- successful sync even when a later event changed the device status.
UPDATE device d
SET last_sync_at = history.last_successful_sync
FROM (
    SELECT device_id, max(occurred_at) AS last_successful_sync
    FROM device_status_history
    WHERE event_type = 'SYNC_SUCCESS'
    GROUP BY device_id
) AS history
WHERE d.device_id = history.device_id
  AND d.last_sync_at IS DISTINCT FROM history.last_successful_sync;

\copy monitoring_plan (plan_id, patient_id, clinician_id, plan_name, start_date, end_date, status) FROM 'data/generated/monitoring_plan.csv' WITH (FORMAT csv, HEADER true)
\copy monitoring_schedule (schedule_id, plan_id, vital_type_id, frequency_type, scheduled_time, days_of_week, interval_minutes, grace_period_minutes, escalation_delay_minutes, expected_source, device_id, schedule_status) FROM 'data/generated/monitoring_schedule.csv' WITH (FORMAT csv, HEADER true)
\copy vital_reading (reading_id, patient_id, vital_type_id, device_id, numeric_value, raw_value, original_unit, recorded_at, received_at, source, quality_status, external_event_id) FROM 'data/generated/vital_reading.csv' WITH (FORMAT csv, HEADER true)
\copy blood_pressure_detail (reading_id, vital_type_id, systolic, diastolic) FROM 'data/generated/blood_pressure_detail.csv' WITH (FORMAT csv, HEADER true)
\copy step_aggregate (reading_id, vital_type_id, activity_date, total_steps, completeness_status, activity_type) FROM 'data/generated/step_aggregate.csv' WITH (FORMAT csv, HEADER true)
\copy sleep_session (reading_id, vital_type_id, sleep_start, sleep_end, session_type, interruption_details) FROM 'data/generated/sleep_session.csv' WITH (FORMAT csv, HEADER true)
\copy reading_context (reading_id, context_type, context_value) FROM 'data/generated/reading_context.csv' WITH (FORMAT csv, HEADER true)
\copy scheduled_reading_occurrence (schedule_id, due_at, grace_deadline_at, status, matched_reading_id, completed_at, missed_at, last_evaluated_at) FROM 'data/generated/scheduled_reading_occurrence.csv' WITH (FORMAT csv, HEADER true)

-- Validate deferred reading/detail constraints before changing identities.
SET CONSTRAINTS ALL IMMEDIATE;

-- COPY preserves the CSV IDs and leaves the identity counters untouched.
SELECT format('ALTER TABLE %I ALTER COLUMN %I RESTART WITH %s',
              table_name, id_column, next_id)
FROM (
    SELECT 'clinician' AS table_name, 'clinician_id' AS id_column,
           coalesce(max(clinician_id), 0) + 1 AS next_id FROM clinician
    UNION ALL SELECT 'patient', 'patient_id',
           coalesce(max(patient_id), 0) + 1 FROM patient
    UNION ALL SELECT 'device', 'device_id',
           coalesce(max(device_id), 0) + 1 FROM device
    UNION ALL SELECT 'monitoring_plan', 'plan_id',
           coalesce(max(plan_id), 0) + 1 FROM monitoring_plan
    UNION ALL SELECT 'monitoring_schedule', 'schedule_id',
           coalesce(max(schedule_id), 0) + 1 FROM monitoring_schedule
    UNION ALL SELECT 'vital_reading', 'reading_id',
           coalesce(max(reading_id), 0) + 1 FROM vital_reading
) AS loaded_identities
\gexec

COMMIT;

SELECT round(extract(epoch FROM clock_timestamp() - :'load_started_at'::timestamptz), 3)
    AS load_seconds;

ANALYZE;

WITH loaded_counts(table_name, row_count) AS (
    SELECT 'clinician', count(*) FROM clinician
    UNION ALL SELECT 'patient', count(*) FROM patient
    UNION ALL SELECT 'user_account', count(*) FROM user_account
    UNION ALL SELECT 'device', count(*) FROM device
    UNION ALL SELECT 'device_status_history', count(*) FROM device_status_history
    UNION ALL SELECT 'monitoring_plan', count(*) FROM monitoring_plan
    UNION ALL SELECT 'monitoring_schedule', count(*) FROM monitoring_schedule
    UNION ALL SELECT 'vital_reading', count(*) FROM vital_reading
    UNION ALL SELECT 'blood_pressure_detail', count(*) FROM blood_pressure_detail
    UNION ALL SELECT 'step_aggregate', count(*) FROM step_aggregate
    UNION ALL SELECT 'sleep_session', count(*) FROM sleep_session
    UNION ALL SELECT 'reading_context', count(*) FROM reading_context
    UNION ALL SELECT 'scheduled_reading_occurrence', count(*) FROM scheduled_reading_occurrence
    UNION ALL SELECT 'vital_type', count(*) FROM vital_type
)
SELECT table_name, row_count, pg_table_size(table_name::regclass) AS table_bytes,
       pg_indexes_size(table_name::regclass) AS index_bytes
FROM loaded_counts
ORDER BY table_name;

SELECT source, count(*) FROM vital_reading GROUP BY source ORDER BY source;
