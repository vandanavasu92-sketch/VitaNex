
-- Validate blood pressure details for VALID readings
CREATE OR REPLACE FUNCTION vitanex_validate_blood_pressure()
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
        FROM vital_reading
        WHERE reading_id = target_reading_id
          AND vital_type_id = 1
          AND quality_status = 'VALID'
    ) THEN
        RETURN NULL;
    END IF;

    -- Retrieve the corresponding blood pressure detail
    SELECT systolic, diastolic
    INTO bp_record
    FROM blood_pressure_detail
    WHERE reading_id = target_reading_id;

    -- Ensure the detail record exists
    IF NOT FOUND THEN
        RAISE EXCEPTION
            'VALID blood pressure reading % requires a detail record',
            target_reading_id;
    END IF;

    -- Validate systolic and diastolic values
    IF bp_record.diastolic <= 0
       OR bp_record.systolic <= bp_record.diastolic THEN
        RAISE EXCEPTION
            'Invalid blood pressure values for reading %',
            target_reading_id;
    END IF;

    RETURN NULL;
END;
$$;


-- Validate the previous reading when a detail is reassigned
CREATE OR REPLACE FUNCTION vitanex_validate_previous_blood_pressure()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.reading_id IS DISTINCT FROM NEW.reading_id THEN
        IF EXISTS (
            SELECT 1
            FROM vital_reading
            WHERE reading_id = OLD.reading_id
              AND vital_type_id = 1
              AND quality_status = 'VALID'
        )
        AND NOT EXISTS (
            SELECT 1
            FROM blood_pressure_detail
            WHERE reading_id = OLD.reading_id
        ) THEN
            RAISE EXCEPTION
                'VALID blood pressure reading % requires a detail record',
                OLD.reading_id;
        END IF;
    END IF;

    RETURN NULL;
END;
$$;



-- Validate when a vital reading is inserted or updated
CREATE CONSTRAINT TRIGGER ct_blood_pressure_reading
AFTER INSERT OR UPDATE ON vital_reading
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_blood_pressure();

-- Validate when blood pressure details are inserted or updated
CREATE CONSTRAINT TRIGGER ct_blood_pressure_detail
AFTER INSERT OR UPDATE ON blood_pressure_detail
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_blood_pressure();


-- Validate when a blood pressure detail record is deleted
CREATE CONSTRAINT TRIGGER ct_blood_pressure_detail_delete
AFTER DELETE ON blood_pressure_detail
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_blood_pressure();



-- Validate the previous reading after detail reassignment
CREATE CONSTRAINT TRIGGER ct_blood_pressure_previous_reading
AFTER UPDATE ON blood_pressure_detail
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_previous_blood_pressure();



-- Validate step aggregates for VALID readings
CREATE OR REPLACE FUNCTION vitanex_validate_steps()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    target_reading_id BIGINT;
    step_count INTEGER;
BEGIN
    target_reading_id := CASE
        WHEN TG_OP = 'DELETE' THEN OLD.reading_id
        ELSE NEW.reading_id
    END;

    -- Only validate current VALID Steps readings
    IF NOT EXISTS (
        SELECT 1
        FROM vital_reading
        WHERE reading_id = target_reading_id
          AND vital_type_id = 8
          AND quality_status = 'VALID'
    ) THEN
        RETURN NULL;
    END IF;

    -- Retrieve the associated step count
    SELECT total_steps
    INTO step_count
    FROM step_aggregate
    WHERE reading_id = target_reading_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION
            'VALID Steps reading % requires a step aggregate',
            target_reading_id;
    END IF;

    IF step_count < 0 THEN
        RAISE EXCEPTION
            'Invalid step count for reading %: %',
            target_reading_id, step_count;
    END IF;

    RETURN NULL;
END;
$$;


-- Validate Steps readings when the parent record changes
CREATE CONSTRAINT TRIGGER ct_steps_reading
AFTER INSERT OR UPDATE ON vital_reading
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_steps();

-- Validate Steps details when inserted, updated, or deleted
CREATE CONSTRAINT TRIGGER ct_steps_detail
AFTER INSERT OR UPDATE OR DELETE ON step_aggregate
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_steps();



-- Validate the previous Steps reading after detail reassignment
CREATE OR REPLACE FUNCTION vitanex_validate_previous_steps()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.reading_id IS DISTINCT FROM NEW.reading_id THEN
        IF EXISTS (
            SELECT 1
            FROM vital_reading
            WHERE reading_id = OLD.reading_id
              AND vital_type_id = 8
              AND quality_status = 'VALID'
        )
        AND NOT EXISTS (
            SELECT 1
            FROM step_aggregate
            WHERE reading_id = OLD.reading_id
        ) THEN
            RAISE EXCEPTION
                'VALID Steps reading % requires a step aggregate',
                OLD.reading_id;
        END IF;
    END IF;

    RETURN NULL;
END;
$$;


-- Check the previous Steps reading after reassignment
CREATE CONSTRAINT TRIGGER ct_steps_previous_reading
AFTER UPDATE ON step_aggregate
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_previous_steps();


-- Validate sleep sessions for VALID readings
CREATE OR REPLACE FUNCTION vitanex_validate_sleep()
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
        FROM vital_reading
        WHERE reading_id = target_reading_id
          AND vital_type_id = 9
          AND quality_status = 'VALID'
    ) THEN
        RETURN NULL;
    END IF;

    -- Retrieve the corresponding sleep session
    SELECT sleep_start, sleep_end
    INTO session_start, session_end
    FROM sleep_session
    WHERE reading_id = target_reading_id;

    -- Ensure the session exists
    IF NOT FOUND THEN
        RAISE EXCEPTION
            'VALID Sleep reading % requires a sleep session',
            target_reading_id;
    END IF;

    -- Validate sleep start and end times
    IF session_end <= session_start THEN
        RAISE EXCEPTION
            'Invalid sleep interval for reading %',
            target_reading_id;
    END IF;

    RETURN NULL;
END;
$$;


-- Validate Sleep readings when the parent record changes
CREATE CONSTRAINT TRIGGER ct_sleep_reading
AFTER INSERT OR UPDATE ON vital_reading
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_sleep();

-- Validate Sleep details when inserted, updated, or deleted
CREATE CONSTRAINT TRIGGER ct_sleep_detail
AFTER INSERT OR UPDATE OR DELETE ON sleep_session
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_sleep();


-- Validate the previous Sleep reading after detail reassignment
CREATE OR REPLACE FUNCTION vitanex_validate_previous_sleep()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.reading_id IS DISTINCT FROM NEW.reading_id THEN
        IF EXISTS (
            SELECT 1
            FROM vital_reading
            WHERE reading_id = OLD.reading_id
              AND vital_type_id = 9
              AND quality_status = 'VALID'
        )
        AND NOT EXISTS (
            SELECT 1
            FROM sleep_session
            WHERE reading_id = OLD.reading_id
        ) THEN
            RAISE EXCEPTION
                'VALID Sleep reading % requires a sleep session',
                OLD.reading_id;
        END IF;
    END IF;

    RETURN NULL;
END;
$$;


-- Check the previous Sleep reading after reassignment
CREATE CONSTRAINT TRIGGER ct_sleep_previous_reading
AFTER UPDATE ON sleep_session
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_previous_sleep();



-- Validate context values against the measurement type
CREATE OR REPLACE FUNCTION vitanex_is_valid_context(
    p_vital_type_id SMALLINT,
    p_context_type VARCHAR,
    p_context_value VARCHAR
)
RETURNS BOOLEAN
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT CASE
        WHEN p_vital_type_id = 1 THEN
            (p_context_type = 'POSTURE'
                AND p_context_value IN ('SEATED', 'STANDING'))
            OR (p_context_type = 'ACTIVITY_STATE'
                AND p_context_value IN ('RESTING', 'POST_EXERCISE'))
            OR (p_context_type = 'MEASUREMENT_ATTEMPT'
                AND p_context_value IN ('INITIAL', 'REPEAT'))

        WHEN p_vital_type_id = 2 THEN
            p_context_type = 'ACTIVITY_STATE'
            AND p_context_value IN (
                'RESTING', 'WALKING', 'EXERCISING', 'SLEEPING'
            )

        WHEN p_vital_type_id = 4 THEN
            p_context_type = 'MEAL_TIMING'
            AND p_context_value IN (
                'FASTING', 'PRE_MEAL', 'POST_MEAL', 'BEDTIME'
            )

        WHEN p_vital_type_id = 5 THEN
            p_context_type = 'MEASUREMENT_SITE'
            AND p_context_value IN (
                'ORAL', 'AXILLARY', 'TYMPANIC', 'TEMPORAL'
            )

        WHEN p_vital_type_id = 6 THEN
            (p_context_type = 'TIME_OF_DAY'
                AND p_context_value IN ('MORNING', 'EVENING'))
            OR (p_context_type = 'MEAL_STATE'
                AND p_context_value IN ('BEFORE_MEAL', 'AFTER_MEAL'))
            OR (p_context_type = 'CLOTHING'
                AND p_context_value IN ('CLOTHED', 'UNCLOTHED'))

        WHEN p_vital_type_id = 7 THEN
            p_context_type = 'ACTIVITY_STATE'
            AND p_context_value IN (
                'RESTING', 'SLEEPING', 'EXERCISING'
            )

        ELSE FALSE
    END;
$$;


-- Validate context against the associated vital reading
CREATE OR REPLACE FUNCTION vitanex_validate_reading_context()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    reading_vital_type SMALLINT;
BEGIN
    SELECT vital_type_id
    INTO reading_vital_type
    FROM vital_reading
    WHERE reading_id = NEW.reading_id;
    
    IF vitanex_is_valid_context(
        reading_vital_type,
        NEW.context_type,
        NEW.context_value
    ) IS NOT TRUE THEN
        RAISE EXCEPTION
            'Invalid context (% = %) for vital type %',
            NEW.context_type,
            NEW.context_value,
            reading_vital_type;
    END IF;

    RETURN NEW;
END;
$$;


-- Validate context when a record is created or modified
CREATE TRIGGER trg_validate_reading_context
BEFORE INSERT OR UPDATE ON reading_context
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_reading_context();




-- Prevent vital type changes that invalidate existing context
CREATE OR REPLACE FUNCTION vitanex_validate_context_on_type_change()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.vital_type_id IS DISTINCT FROM NEW.vital_type_id THEN

        IF EXISTS (
            SELECT 1
            FROM reading_context rc
            WHERE rc.reading_id = NEW.reading_id
              AND vitanex_is_valid_context(
                  NEW.vital_type_id,
                  rc.context_type,
                  rc.context_value
              ) IS NOT TRUE
        ) THEN
            RAISE EXCEPTION
                'Cannot change vital type for reading %: existing context is incompatible',
                NEW.reading_id;
        END IF;

    END IF;

    RETURN NEW;
END;
$$;


-- Validate existing context when the measurement type changes
CREATE TRIGGER trg_context_on_type_change
BEFORE UPDATE OF vital_type_id ON vital_reading
FOR EACH ROW
EXECUTE FUNCTION vitanex_validate_context_on_type_change();
