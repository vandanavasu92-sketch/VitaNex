-- Enforce supported input limits on new and updated rows without rewriting history.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL search_path = public, pg_catalog;

ALTER TABLE public.vital_reading
    DROP CONSTRAINT ck_vital_reading_values,
    DROP CONSTRAINT ck_vital_reading_valid_range,
    ADD CONSTRAINT ck_vital_reading_values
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
                        AND raw_value IS NOT NULL
                        AND raw_value IN ('HI', 'LO')
                    )
                )
            )
        ) NOT VALID,
    ADD CONSTRAINT ck_vital_reading_valid_range
        CHECK (
            numeric_value IS NULL
            OR (
                numeric_value NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
                AND (
                    quality_status <> 'VALID'
                    OR CASE vital_type_id
                        WHEN 2 THEN numeric_value BETWEEN 20 AND 300
                        WHEN 3 THEN numeric_value BETWEEN 1 AND 100
                        WHEN 4 THEN numeric_value BETWEEN 10 AND 1000
                        WHEN 5 THEN numeric_value BETWEEN 25 AND 45
                        WHEN 6 THEN numeric_value BETWEEN 1 AND 500
                        WHEN 7 THEN numeric_value BETWEEN 1 AND 100
                        ELSE false
                    END
                )
            )
        ) NOT VALID;
CREATE OR REPLACE FUNCTION public.vitanex_validate_blood_pressure()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$

DECLARE
    bp_record RECORD;
    target_reading_id BIGINT;
BEGIN
    target_reading_id := CASE
        WHEN TG_OP = 'DELETE' THEN OLD.reading_id
        ELSE NEW.reading_id
    END;

    -- Skip readings that are not valid blood pressure readings
    IF NOT EXISTS (
        SELECT 1
        FROM public.vital_reading
        WHERE reading_id = target_reading_id
          AND vital_type_id = 1
          AND quality_status = 'VALID'
    ) THEN
        RETURN NULL;
    END IF;

    -- Retrieve the corresponding blood pressure detail
    SELECT systolic, diastolic
    INTO bp_record
    FROM public.blood_pressure_detail
    WHERE reading_id = target_reading_id;

    -- Ensure the detail record exists
    IF NOT FOUND THEN
        RAISE EXCEPTION
            'VALID blood pressure reading % requires a detail record',
            target_reading_id;
    END IF;

    -- Validate systolic and diastolic values
    IF bp_record.systolic NOT BETWEEN 40 AND 300
       OR bp_record.diastolic NOT BETWEEN 20 AND 200
       OR bp_record.systolic <= bp_record.diastolic THEN
        RAISE EXCEPTION
            'Invalid blood pressure values for reading %',
            target_reading_id;
    END IF;

    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION public.vitanex_validate_steps()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    target_reading_id BIGINT;
    step_count INTEGER;
    step_date DATE;
BEGIN
    target_reading_id := CASE
        WHEN TG_OP = 'DELETE' THEN OLD.reading_id
        ELSE NEW.reading_id
    END;

    -- Only validate current VALID Steps readings
    IF NOT EXISTS (
        SELECT 1
        FROM public.vital_reading
        WHERE reading_id = target_reading_id
          AND vital_type_id = 8
          AND quality_status = 'VALID'
    ) THEN
        RETURN NULL;
    END IF;

    -- Retrieve the associated step count
    SELECT total_steps, activity_date
    INTO step_count, step_date
    FROM public.step_aggregate
    WHERE reading_id = target_reading_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION
            'VALID Steps reading % requires a step aggregate',
            target_reading_id;
    END IF;

    IF step_count NOT BETWEEN 0 AND 100000
       OR NOT isfinite(step_date)
       OR step_date > (statement_timestamp() AT TIME ZONE 'UTC')::date THEN
        RAISE EXCEPTION 'Invalid Steps measurement for reading %', target_reading_id;
    END IF;

    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION public.vitanex_validate_sleep()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    target_reading_id BIGINT;
    session_start TIMESTAMPTZ;
    session_end TIMESTAMPTZ;
BEGIN
    target_reading_id := CASE
        WHEN TG_OP = 'DELETE' THEN OLD.reading_id
        ELSE NEW.reading_id
    END;

    -- Only validate current VALID Sleep readings
    IF NOT EXISTS (
        SELECT 1
        FROM public.vital_reading
        WHERE reading_id = target_reading_id
          AND vital_type_id = 9
          AND quality_status = 'VALID'
    ) THEN
        RETURN NULL;
    END IF;

    -- Retrieve the corresponding sleep session
    SELECT sleep_start, sleep_end
    INTO session_start, session_end
    FROM public.sleep_session
    WHERE reading_id = target_reading_id;

    -- Ensure the session exists
    IF NOT FOUND THEN
        RAISE EXCEPTION
            'VALID Sleep reading % requires a sleep session',
            target_reading_id;
    END IF;

    -- Validate sleep start and end times
    IF NOT isfinite(session_start) OR NOT isfinite(session_end) THEN
        RAISE EXCEPTION 'Invalid sleep timestamps for reading %', target_reading_id;
    END IF;

    IF session_end > statement_timestamp()
       OR EXTRACT(EPOCH FROM session_end - session_start) NOT BETWEEN 60 AND 86400 THEN
        RAISE EXCEPTION
            'Invalid sleep interval for reading %',
            target_reading_id;
    END IF;

    RETURN NULL;
END;
$$;

COMMIT;
