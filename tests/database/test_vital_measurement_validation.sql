\set ON_ERROR_STOP on
BEGIN;
SET LOCAL TIME ZONE 'Pacific/Kiritimati';

CREATE FUNCTION pg_temp.check_measurement(
    vital smallint, value numeric, raw text, detail_sql text, expected boolean
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    reading bigint;
    accepted boolean := false;
BEGIN
    BEGIN
        INSERT INTO vital_reading
            (patient_id, vital_type_id, numeric_value, raw_value, recorded_at, received_at, source)
        VALUES (current_setting('fixture.patient')::bigint, vital, value, raw, now(), now(), 'MANUAL')
        RETURNING reading_id INTO reading;
        IF detail_sql IS NOT NULL THEN
            EXECUTE detail_sql USING reading;
        END IF;
        SET CONSTRAINTS ALL IMMEDIATE;
        SET CONSTRAINTS ALL DEFERRED;
        accepted := true;
    EXCEPTION WHEN check_violation OR raise_exception OR numeric_value_out_of_range THEN
        IF expected THEN
            RAISE;
        END IF;
    END;
    IF accepted <> expected THEN
        RAISE EXCEPTION 'Unexpected acceptance for vital %, numeric value %, detail %', vital, value, detail_sql;
    END IF;
END;
$$;

DO $$
DECLARE
    clinician bigint;
    patient bigint;
    test record;
    identifier bigint;
    prior_bp bigint;
    previous integer;
BEGIN
    INSERT INTO clinician (first_name, last_name, email)
    VALUES ('Measurement', 'Fixture', 'measurement-validation-clinician@example.test')
    RETURNING clinician_id INTO clinician;
    INSERT INTO patient (clinician_id, first_name, last_name, email, date_of_birth)
    VALUES (clinician, 'Measurement', 'Fixture', 'measurement-validation-patient@example.test', DATE '1990-01-01')
    RETURNING patient_id INTO patient;
    PERFORM set_config('fixture.patient', patient::text, true);

    FOR test IN SELECT * FROM (VALUES
        (2,20,300), (3,1,100), (4,10,1000), (5,25,45), (6,1,500), (7,1,100)
    ) AS v(vital, minimum, maximum) LOOP
        PERFORM pg_temp.check_measurement(test.vital::smallint, test.minimum, NULL, NULL, true);
        PERFORM pg_temp.check_measurement(test.vital::smallint, test.maximum, NULL, NULL, true);
        PERFORM pg_temp.check_measurement(test.vital::smallint, test.minimum - 0.01, NULL, NULL, false);
        PERFORM pg_temp.check_measurement(test.vital::smallint, test.maximum + 0.01, NULL, NULL, false);
    END LOOP;
    PERFORM pg_temp.check_measurement(2::smallint, 500, NULL, NULL, false);
    PERFORM pg_temp.check_measurement(2::smallint, 'NaN', NULL, NULL, false);
    PERFORM pg_temp.check_measurement(2::smallint, 'Infinity', NULL, NULL, false);
    PERFORM pg_temp.check_measurement(4::smallint, NULL, 'HI', NULL, true);
    PERFORM pg_temp.check_measurement(4::smallint, NULL, 'LO', NULL, true);
    PERFORM pg_temp.check_measurement(4::smallint, 100, 'HI', NULL, false);
    PERFORM pg_temp.check_measurement(4::smallint, NULL, NULL, NULL, false);

    FOR test IN SELECT * FROM (VALUES
        (40,20,true), (300,200,true), (39,20,false), (301,80,false),
        (100,19,false), (260,201,false), (80,80,false), (185,95,true), (190,96,true)
    ) AS v(systolic, diastolic, accepted) LOOP
        PERFORM pg_temp.check_measurement(1::smallint, NULL, NULL,
            format('INSERT INTO blood_pressure_detail(reading_id,systolic,diastolic) VALUES ($1,%s,%s)',
                   test.systolic, test.diastolic), test.accepted);
    END LOOP;
    PERFORM pg_temp.check_measurement(1::smallint, NULL, NULL, NULL, false);

    FOR test IN SELECT * FROM (VALUES
        (0,0,true), (100000,0,true), (-1,0,false), (100001,0,false), (100,1,false)
    ) AS v(steps, days_ahead, accepted) LOOP
        PERFORM pg_temp.check_measurement(8::smallint, NULL, NULL,
            format($stmt$INSERT INTO step_aggregate(reading_id,activity_date,total_steps,completeness_status)
                VALUES ($1,(statement_timestamp() AT TIME ZONE 'UTC')::date + %s,%s,'COMPLETE')$stmt$,
                   test.days_ahead, test.steps), test.accepted);
    END LOOP;

    FOR test IN SELECT * FROM (VALUES ('-infinity'), ('infinity')) AS v(activity_date) LOOP
        PERFORM pg_temp.check_measurement(8::smallint, NULL, NULL,
            format($stmt$INSERT INTO step_aggregate(reading_id,activity_date,total_steps,completeness_status)
                VALUES ($1,%L::date,0,'COMPLETE')$stmt$, test.activity_date), false);
    END LOOP;

    FOR test IN SELECT * FROM (VALUES
        (60,false,true), (86400,false,true), (59.999999,false,false), (86400.000001,false,false),
        (0,false,false), (-1,false,false), (60,true,false)
    ) AS v(seconds, future_end, accepted) LOOP
        PERFORM pg_temp.check_measurement(9::smallint, NULL, NULL,
            format($stmt$INSERT INTO sleep_session (reading_id,sleep_start,sleep_end)
                SELECT $1, ending - interval '%s seconds', ending
                FROM (SELECT now() + interval '%s' AS ending) AS session_time$stmt$,
                test.seconds, CASE WHEN test.future_end THEN '1 hour' ELSE '-1 hour' END), test.accepted);
    END LOOP;

    INSERT INTO vital_reading
        (patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status)
    VALUES (patient,2,500,now(),now(),'MANUAL','QUESTIONABLE')
    RETURNING reading_id INTO identifier;
    BEGIN
        UPDATE vital_reading SET quality_status = 'VALID' WHERE reading_id = identifier;
        RAISE EXCEPTION 'Out-of-range reading was promoted to VALID';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
    ASSERT (SELECT quality_status = 'QUESTIONABLE' FROM vital_reading WHERE reading_id = identifier);

    SELECT reading_id, systolic INTO STRICT prior_bp, previous
    FROM blood_pressure_detail WHERE reading_id IN (SELECT reading_id FROM vital_reading WHERE patient_id = patient)
        AND systolic = 185;
    BEGIN
        UPDATE blood_pressure_detail SET systolic = 301 WHERE reading_id = prior_bp;
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION 'Out-of-range detail update passed';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM NOT LIKE 'Invalid blood pressure values for reading %' THEN
            RAISE;
        END IF;
    END;
    ASSERT (SELECT systolic = previous FROM blood_pressure_detail WHERE reading_id = prior_bp);
END;
$$;

\echo 'PASS direct SQL boundaries, UTC date, elapsed sleep, detail rollback and quality status'
ROLLBACK;
