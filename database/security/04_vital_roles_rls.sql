
-- VitaNex: Role-based access and row-level security
-- for vital measurements and associated details.

BEGIN;

-- Remove public access.

REVOKE ALL ON
    vital_type,
    vital_reading,
    blood_pressure_detail,
    step_aggregate,
    sleep_session,
    reading_context
FROM PUBLIC;

-- Shared measurement catalog.

GRANT SELECT ON vital_type
TO vitanex_patient, vitanex_clinician;

-- Read permissions.

GRANT SELECT ON
    vital_reading,
    blood_pressure_detail,
    step_aggregate,
    sleep_session,
    reading_context
TO vitanex_patient, vitanex_clinician;

-- Patient measurement entry permissions.

GRANT INSERT ON
    vital_reading,
    blood_pressure_detail,
    step_aggregate,
    sleep_session,
    reading_context
TO vitanex_patient;

GRANT USAGE ON SEQUENCE
    vital_reading_reading_id_seq,
    reading_context_context_id_seq
TO vitanex_patient;

-- Enable row-level security.

ALTER TABLE vital_reading ENABLE ROW LEVEL SECURITY;
ALTER TABLE blood_pressure_detail ENABLE ROW LEVEL SECURITY;
ALTER TABLE step_aggregate ENABLE ROW LEVEL SECURITY;
ALTER TABLE sleep_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE reading_context ENABLE ROW LEVEL SECURITY;

-- Parent vital reading policies.

CREATE POLICY sel_vital_reading
ON vital_reading
FOR SELECT
TO vitanex_patient, vitanex_clinician
USING (
    vitanex_can_see_patient(patient_id)
);

CREATE POLICY ins_vital_reading
ON vital_reading
FOR INSERT
TO vitanex_patient
WITH CHECK (
    patient_id = vitanex_patient_identity()
);

-- Blood pressure detail policies.

CREATE POLICY sel_blood_pressure_detail
ON blood_pressure_detail
FOR SELECT
TO vitanex_patient, vitanex_clinician
USING (
    EXISTS (
        SELECT 1
        FROM vital_reading vr
        WHERE vr.reading_id =
              blood_pressure_detail.reading_id
    )
);

CREATE POLICY ins_blood_pressure_detail
ON blood_pressure_detail
FOR INSERT
TO vitanex_patient
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM vital_reading vr
        WHERE vr.reading_id =
              blood_pressure_detail.reading_id
          AND vr.patient_id = vitanex_patient_identity()
    )
);

-- Step aggregate policies.

CREATE POLICY sel_step_aggregate
ON step_aggregate
FOR SELECT
TO vitanex_patient, vitanex_clinician
USING (
    EXISTS (
        SELECT 1
        FROM vital_reading vr
        WHERE vr.reading_id = step_aggregate.reading_id
    )
);

CREATE POLICY ins_step_aggregate
ON step_aggregate
FOR INSERT
TO vitanex_patient
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM vital_reading vr
        WHERE vr.reading_id = step_aggregate.reading_id
          AND vr.patient_id = vitanex_patient_identity()
    )
);

-- Sleep session policies.

CREATE POLICY sel_sleep_session
ON sleep_session
FOR SELECT
TO vitanex_patient, vitanex_clinician
USING (
    EXISTS (
        SELECT 1
        FROM vital_reading vr
        WHERE vr.reading_id = sleep_session.reading_id
    )
);

CREATE POLICY ins_sleep_session
ON sleep_session
FOR INSERT
TO vitanex_patient
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM vital_reading vr
        WHERE vr.reading_id = sleep_session.reading_id
          AND vr.patient_id = vitanex_patient_identity()
    )
);

-- Reading context policies.

CREATE POLICY sel_reading_context
ON reading_context
FOR SELECT
TO vitanex_patient, vitanex_clinician
USING (
    EXISTS (
        SELECT 1
        FROM vital_reading vr
        WHERE vr.reading_id = reading_context.reading_id
    )
);

CREATE POLICY ins_reading_context
ON reading_context
FOR INSERT
TO vitanex_patient
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM vital_reading vr
        WHERE vr.reading_id = reading_context.reading_id
          AND vr.patient_id = vitanex_patient_identity()
    )
);

-- No direct UPDATE or DELETE permissions for end users.

COMMIT;
