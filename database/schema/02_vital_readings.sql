
-- VitaNex: Vital Measurements Schema

-- Table 1: Vital Type
-- Catalog of the nine supported measurements

CREATE TABLE vital_type (
    vital_type_id SMALLINT PRIMARY KEY
        CHECK (vital_type_id BETWEEN 1 AND 9),

    vital_name VARCHAR(60) NOT NULL UNIQUE,

    canonical_unit VARCHAR(20) NOT NULL,

    category VARCHAR(10) NOT NULL
        CHECK (category IN ('CLINICAL', 'WELLNESS')),

    description TEXT
);


-- Seed the catalog of supported vital types
INSERT INTO vital_type
    (vital_type_id, vital_name, canonical_unit, category, description)
VALUES
    (1, 'Blood Pressure', 'mmHg', 'CLINICAL',
     'Systolic and diastolic blood pressure'),

    (2, 'Heart Rate', 'bpm', 'CLINICAL',
     'Heartbeats per minute'),

    (3, 'SpO2', '%', 'CLINICAL',
     'Blood oxygen saturation percentage'),

    (4, 'Blood Glucose', 'mg/dL', 'CLINICAL',
     'Blood glucose concentration'),

    (5, 'Body Temperature', 'C', 'CLINICAL',
     'Body temperature in degrees Celsius'),

    (6, 'Body Weight', 'kg', 'CLINICAL',
     'Body weight in kilograms'),

    (7, 'Respiratory Rate', 'breaths/min', 'CLINICAL',
     'Number of breaths per minute'),

    (8, 'Steps', 'steps/day', 'WELLNESS',
     'Daily step count'),

    (9, 'Sleep', 'minutes/session', 'WELLNESS',
     'Sleep duration per session');




-- Store patient vital measurements
CREATE TABLE vital_reading (
    reading_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    patient_id BIGINT NOT NULL
        REFERENCES patient(patient_id),

    vital_type_id SMALLINT NOT NULL
        REFERENCES vital_type(vital_type_id),

    device_id BIGINT,

    numeric_value NUMERIC(10,2),
    raw_value VARCHAR(20),
    original_unit VARCHAR(20),

    recorded_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL,

    source VARCHAR(10) NOT NULL
        CHECK (source IN ('DEVICE', 'MANUAL')),

    
    quality_status VARCHAR(12) NOT NULL DEFAULT 'VALID'
        CHECK (
            quality_status IN (
                'VALID',
                'QUESTIONABLE',
                'INVALID',
                'QUARANTINED'
            )
        ),

    external_event_id VARCHAR(100),

    CONSTRAINT fk_vital_reading_device_patient
        FOREIGN KEY (device_id, patient_id)
        REFERENCES device(device_id, patient_id),

    CONSTRAINT ck_vital_reading_received_at
        CHECK (received_at >= recorded_at),

    CONSTRAINT ck_vital_reading_source
        CHECK (
            (source = 'DEVICE' AND device_id IS NOT NULL)
            OR
            (source = 'MANUAL' AND device_id IS NULL)
        ),

    CONSTRAINT uq_vital_reading_id_type
        UNIQUE (reading_id, vital_type_id),

    CONSTRAINT ck_vital_reading_values
        CHECK (
            (
                vital_type_id IN (1, 8, 9)
                AND numeric_value IS NULL
                AND raw_value IS NULL
            )
            OR
            (
                vital_type_id IN (2, 3, 4, 5, 6, 7)
                AND (
                    (numeric_value IS NOT NULL AND raw_value IS NULL)
                    OR
                    (
                        vital_type_id = 4
                        AND numeric_value IS NULL
                        AND raw_value IN ('HI', 'LO')
                    )
                )
            )
        ),

    CONSTRAINT ck_vital_reading_valid_range
        CHECK (
            quality_status <> 'VALID'
            OR numeric_value IS NULL
            OR (
                numeric_value > 0
                AND (vital_type_id <> 3 OR numeric_value <= 100)
            )
        ),

    CONSTRAINT ck_vital_reading_original_unit
        CHECK (
            original_unit IS NULL
            OR vital_type_id IN (4, 5, 6)
        )
);



-- Prevent duplicate events from the same device
CREATE UNIQUE INDEX ux_vital_reading_device_event
ON vital_reading (device_id, external_event_id)
WHERE device_id IS NOT NULL
  AND external_event_id IS NOT NULL;


-- Store systolic and diastolic blood pressure values
CREATE TABLE blood_pressure_detail (
    reading_id BIGINT PRIMARY KEY,

    vital_type_id SMALLINT NOT NULL DEFAULT 1
        CHECK (vital_type_id = 1),

    systolic SMALLINT NOT NULL,
    diastolic SMALLINT NOT NULL,

    CONSTRAINT fk_blood_pressure_reading
        FOREIGN KEY (reading_id, vital_type_id)
        REFERENCES vital_reading (reading_id, vital_type_id)
        ON DELETE CASCADE
);


-- Store daily step-count aggregates
CREATE TABLE step_aggregate (
    reading_id BIGINT PRIMARY KEY,

    vital_type_id SMALLINT NOT NULL DEFAULT 8
        CHECK (vital_type_id = 8),

    activity_date DATE NOT NULL,

    total_steps INTEGER NOT NULL,

    completeness_status VARCHAR(10) NOT NULL
        CHECK (completeness_status IN ('PARTIAL', 'COMPLETE')),

    activity_type VARCHAR(20)
        CHECK (activity_type IN ('WALKING', 'RUNNING', 'MIXED')),

    CONSTRAINT fk_step_aggregate_reading
        FOREIGN KEY (reading_id, vital_type_id)
        REFERENCES vital_reading (reading_id, vital_type_id)
        ON DELETE CASCADE
);


-- Store patient sleep sessions
CREATE TABLE sleep_session (
    reading_id BIGINT PRIMARY KEY,

    vital_type_id SMALLINT NOT NULL DEFAULT 9
        CHECK (vital_type_id = 9),

    sleep_start TIMESTAMPTZ NOT NULL,
    sleep_end TIMESTAMPTZ NOT NULL,

    duration_minutes INTEGER GENERATED ALWAYS AS (
        (EXTRACT(EPOCH FROM (sleep_end - sleep_start)) / 60)::INTEGER
    ) STORED,

    session_type VARCHAR(10)
        CHECK (session_type IN ('NIGHT', 'NAP')),

    interruption_details JSONB,

    CONSTRAINT fk_sleep_session_reading
        FOREIGN KEY (reading_id, vital_type_id)
        REFERENCES vital_reading (reading_id, vital_type_id)
        ON DELETE CASCADE
);


-- Store measurement-specific context
CREATE TABLE reading_context (
    context_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    reading_id BIGINT NOT NULL
        REFERENCES vital_reading(reading_id)
        ON DELETE CASCADE,

    context_type VARCHAR(30) NOT NULL,

    context_value VARCHAR(30) NOT NULL,

    CONSTRAINT uq_reading_context_type
        UNIQUE (reading_id, context_type)
);
