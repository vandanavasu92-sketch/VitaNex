-- VitaNex Phase 2: Member 1 only (7 tables), extracted from approved schema.
-- IMPORTANT: monitoring_schedule references vital_type (Member 2).
-- Integrate vital_type creation before executing monitoring_schedule.
-- Run against a FRESH database only. Do not run over your existing 22-table database.
BEGIN;

CREATE TABLE clinician (
 clinician_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 first_name VARCHAR(80) NOT NULL, last_name VARCHAR(80) NOT NULL,
 email VARCHAR(255) NOT NULL UNIQUE, specialty VARCHAR(80), phone VARCHAR(30),
 account_status VARCHAR(10) NOT NULL DEFAULT 'ACTIVE' CHECK (account_status IN ('ACTIVE','INACTIVE')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), CHECK (position('@' in email)>1)
);

CREATE TABLE patient (
 patient_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 clinician_id BIGINT NOT NULL REFERENCES clinician(clinician_id),
 first_name VARCHAR(80) NOT NULL, last_name VARCHAR(80) NOT NULL,
 date_of_birth DATE NOT NULL, email VARCHAR(255) NOT NULL UNIQUE, phone VARCHAR(30),
 account_status VARCHAR(10) NOT NULL DEFAULT 'ACTIVE' CHECK (account_status IN ('ACTIVE','INACTIVE')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), CHECK (position('@' in email)>1)
);

CREATE TABLE device (
 device_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
 device_type VARCHAR(30) NOT NULL CHECK (device_type IN ('BP_MONITOR','SMARTWATCH','PULSE_OXIMETER','GLUCOSE_METER','CGM','THERMOMETER','SMART_SCALE','RESPIRATORY_MONITOR','FITNESS_TRACKER','SLEEP_TRACKER')),
 device_name VARCHAR(100) NOT NULL, device_identifier VARCHAR(100) NOT NULL UNIQUE,
 current_status VARCHAR(15) NOT NULL DEFAULT 'DISCONNECTED' CHECK (current_status IN ('CONNECTED','DISCONNECTED','LOW_BATTERY','SYNC_ERROR','SENSOR_ERROR','NOT_WORN')),
 battery_level SMALLINT CHECK (battery_level BETWEEN 0 AND 100), last_sync_at TIMESTAMPTZ,
 sync_timeout_minutes INTEGER NOT NULL DEFAULT 60 CHECK (sync_timeout_minutes>0),
 registered_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(device_id,patient_id)
);

CREATE TABLE device_status_history (
 device_event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 device_id BIGINT NOT NULL REFERENCES device(device_id),
 event_type VARCHAR(15) NOT NULL CHECK (event_type IN ('CONNECTED','DISCONNECTED','RECONNECTED','LOW_BATTERY','SYNC_SUCCESS','SYNC_FAILURE','SENSOR_ERROR','NOT_WORN')),
 occurred_at TIMESTAMPTZ NOT NULL, received_at TIMESTAMPTZ NOT NULL,
 event_details JSONB, CHECK(received_at>=occurred_at)
);

CREATE TABLE monitoring_plan (
 plan_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 patient_id BIGINT NOT NULL REFERENCES patient(patient_id), clinician_id BIGINT NOT NULL REFERENCES clinician(clinician_id),
 plan_name VARCHAR(120) NOT NULL, start_date DATE NOT NULL, end_date DATE,
 status VARCHAR(10) NOT NULL DEFAULT 'ACTIVE' CHECK(status IN('ACTIVE','COMPLETED','CANCELLED')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), CHECK(end_date IS NULL OR end_date>=start_date)
);

-- CREATE TABLE monitoring_schedule (
--  schedule_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
--  plan_id BIGINT NOT NULL REFERENCES monitoring_plan(plan_id),
--  vital_type_id SMALLINT NOT NULL REFERENCES vital_type(vital_type_id),
--  frequency_type VARCHAR(15) NOT NULL CHECK(frequency_type IN('DAILY','SPECIFIC_DAYS','INTERVAL')),
--  scheduled_time TIME, days_of_week SMALLINT[], interval_minutes INTEGER,
--  grace_period_minutes INTEGER NOT NULL DEFAULT 30 CHECK(grace_period_minutes>=0),
--  escalation_delay_minutes INTEGER CHECK(escalation_delay_minutes>0),
--  expected_source VARCHAR(10) NOT NULL CHECK(expected_source IN('DEVICE','MANUAL')),
--  device_id BIGINT REFERENCES device(device_id),
--  schedule_status VARCHAR(10) NOT NULL DEFAULT 'ACTIVE' CHECK(schedule_status IN('ACTIVE','PAUSED','ENDED')),
--  UNIQUE(plan_id,vital_type_id,scheduled_time),
--  CHECK((frequency_type='DAILY' AND scheduled_time IS NOT NULL AND days_of_week IS NULL AND interval_minutes IS NULL)
--   OR (frequency_type='SPECIFIC_DAYS' AND scheduled_time IS NOT NULL AND days_of_week IS NOT NULL AND interval_minutes IS NULL)
--   OR (frequency_type='INTERVAL' AND scheduled_time IS NULL AND days_of_week IS NULL AND interval_minutes>0)),
--  CHECK(days_of_week IS NULL OR (array_length(days_of_week,1)>0 AND days_of_week <@ ARRAY[1,2,3,4,5,6,7]::SMALLINT[])),
--  CHECK((expected_source='DEVICE' AND device_id IS NOT NULL) OR (expected_source='MANUAL' AND device_id IS NULL))
-- );

CREATE TABLE user_account (
  user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email VARCHAR(255) NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role VARCHAR(10) NOT NULL CHECK (role IN ('PATIENT','CLINICIAN')),
  patient_id BIGINT UNIQUE REFERENCES patient(patient_id),
  clinician_id BIGINT UNIQUE REFERENCES clinician(clinician_id),
  account_status VARCHAR(10) NOT NULL DEFAULT 'ACTIVE'
    CHECK (account_status IN ('ACTIVE','INACTIVE')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (position('@' IN email) > 1),
  CHECK (length(password_hash) > 20),
  CONSTRAINT ck_user_account_role_profile CHECK (
    (role='PATIENT' AND patient_id IS NOT NULL AND clinician_id IS NULL)
    OR (role='CLINICIAN' AND clinician_id IS NOT NULL AND patient_id IS NULL)
  )
);

COMMIT;
