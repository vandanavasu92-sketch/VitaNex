-- Read-only validation for the complete VitaNex synthetic demo dataset.
-- Run only after setup_demo_database.py has completed successfully.
\set ON_ERROR_STOP on

DO $$
DECLARE
    item RECORD;
    actual_count BIGINT;
    mismatches TEXT := '';
BEGIN
    FOR item IN
        SELECT * FROM (VALUES
            ('clinician', 60::BIGINT),
            ('patient', 3000::BIGINT),
            ('user_account', 3060::BIGINT),
            ('device', 7200::BIGINT),
            ('device_status_history', 14400::BIGINT),
            ('monitoring_plan', 3000::BIGINT),
            ('monitoring_schedule', 23450::BIGINT),
            ('vital_reading', 1175055::BIGINT),
            ('blood_pressure_detail', 106020::BIGINT),
            ('step_aggregate', 53010::BIGINT),
            ('sleep_session', 44175::BIGINT),
            ('reading_context', 945345::BIGINT),
            ('scheduled_reading_occurrence', 1236900::BIGINT),
            ('alert_rule', 7200::BIGINT),
            ('alert', 3000::BIGINT),
            ('alert_evidence', 4800::BIGINT),
            ('alert_status_history', 6720::BIGINT),
            ('clinical_review', 1200::BIGINT),
            ('clinical_note', 900::BIGINT),
            ('follow_up', 1200::BIGINT),
            ('notification', 12600::BIGINT),
            ('vital_type', 9::BIGINT)
        ) AS expected(table_name, expected_count)
    LOOP
        EXECUTE format('SELECT count(*) FROM public.%I', item.table_name)
            INTO actual_count;
        IF actual_count <> item.expected_count THEN
            mismatches := mismatches || format(
                '%s expected %s, found %s; ',
                item.table_name, item.expected_count, actual_count
            );
        END IF;
    END LOOP;

    IF mismatches <> '' THEN
        RAISE EXCEPTION 'Synthetic data count validation failed: %', mismatches;
    END IF;

    IF EXISTS (
        SELECT 1 FROM patient p
        LEFT JOIN clinician c ON c.clinician_id = p.clinician_id
        WHERE c.clinician_id IS NULL
    ) THEN
        RAISE EXCEPTION 'Found a patient without a valid assigned clinician';
    END IF;

    IF EXISTS (
        SELECT 1 FROM monitoring_plan mp
        LEFT JOIN patient p ON p.patient_id = mp.patient_id
        LEFT JOIN clinician c ON c.clinician_id = mp.clinician_id
        WHERE p.patient_id IS NULL OR c.clinician_id IS NULL
           OR p.clinician_id <> mp.clinician_id
    ) THEN
        RAISE EXCEPTION 'Found a monitoring plan with inconsistent patient/clinician ownership';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM vital_reading vr
        JOIN device d ON d.device_id = vr.device_id
        WHERE vr.patient_id <> d.patient_id
    ) THEN
        RAISE EXCEPTION 'Found a vital reading linked to another patient''s device';
    END IF;

    IF EXISTS (
        SELECT 1 FROM vital_reading vr
        LEFT JOIN blood_pressure_detail bp ON bp.reading_id = vr.reading_id
        WHERE vr.vital_type_id = 1 AND vr.quality_status = 'VALID'
          AND bp.reading_id IS NULL
    ) THEN
        RAISE EXCEPTION 'Found a valid blood-pressure reading without its detail row';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM scheduled_reading_occurrence o
        JOIN monitoring_schedule s ON s.schedule_id = o.schedule_id
        JOIN monitoring_plan mp ON mp.plan_id = s.plan_id
        JOIN vital_reading vr ON vr.reading_id = o.matched_reading_id
        WHERE o.matched_reading_id IS NOT NULL
          AND (vr.patient_id <> mp.patient_id
               OR vr.vital_type_id <> s.vital_type_id
               OR vr.quality_status <> 'VALID')
    ) THEN
        RAISE EXCEPTION 'Found a scheduled occurrence matched to an incompatible reading';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM alert a
        JOIN alert_rule ar ON ar.rule_id = a.primary_rule_id
        JOIN monitoring_plan mp ON mp.plan_id = ar.plan_id
        WHERE a.patient_id <> mp.patient_id
           OR a.vital_type_id <> ar.vital_type_id
           OR a.clinician_id <> (SELECT p.clinician_id FROM patient p WHERE p.patient_id = a.patient_id)
    ) THEN
        RAISE EXCEPTION 'Found an alert with inconsistent patient, rule, vital type, or clinician';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM alert_evidence e
        JOIN alert a ON a.alert_id = e.alert_id
        JOIN vital_reading vr ON vr.reading_id = e.reading_id
        WHERE vr.patient_id <> a.patient_id
           OR vr.vital_type_id <> a.vital_type_id
           OR vr.quality_status <> 'VALID'
           OR e.rule_id <> a.primary_rule_id
    ) THEN
        RAISE EXCEPTION 'Found alert evidence linked to an incompatible reading';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM clinical_review cr
        JOIN alert a ON a.alert_id = cr.alert_id
        WHERE cr.clinician_id <> a.clinician_id
    ) THEN
        RAISE EXCEPTION 'Found a clinical review assigned to the wrong clinician';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM clinical_note n
        JOIN clinical_review cr ON cr.review_id = n.review_id
        JOIN alert a ON a.alert_id = cr.alert_id
        WHERE n.patient_id <> a.patient_id
           OR n.clinician_id <> a.clinician_id
    ) THEN
        RAISE EXCEPTION 'Found a clinical note linked to a review with inconsistent ownership';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM follow_up f
        JOIN clinical_review cr ON cr.review_id = f.review_id
        JOIN alert a ON a.alert_id = cr.alert_id
        WHERE f.patient_id <> a.patient_id
           OR f.clinician_id <> a.clinician_id
    ) THEN
        RAISE EXCEPTION 'Found a follow-up linked to a review with inconsistent ownership';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM notification n
        LEFT JOIN alert a ON a.alert_id = n.alert_id
        LEFT JOIN follow_up f ON f.followup_id = n.followup_id
        WHERE (n.alert_id IS NOT NULL AND (a.patient_id <> n.patient_id OR
               (n.recipient_clinician_id IS NOT NULL AND n.recipient_clinician_id <> a.clinician_id)))
           OR (n.followup_id IS NOT NULL AND (f.patient_id <> n.patient_id OR
               (n.recipient_clinician_id IS NOT NULL AND n.recipient_clinician_id <> f.clinician_id)))
    ) THEN
        RAISE EXCEPTION 'Found a notification with an inconsistent source or recipient';
    END IF;
END $$;

SELECT table_name, row_count
FROM (
    SELECT 'clinician' AS table_name, count(*) AS row_count FROM clinician
    UNION ALL SELECT 'patient', count(*) FROM patient
    UNION ALL SELECT 'device', count(*) FROM device
    UNION ALL SELECT 'monitoring_plan', count(*) FROM monitoring_plan
    UNION ALL SELECT 'monitoring_schedule', count(*) FROM monitoring_schedule
    UNION ALL SELECT 'vital_reading', count(*) FROM vital_reading
    UNION ALL SELECT 'scheduled_reading_occurrence', count(*) FROM scheduled_reading_occurrence
    UNION ALL SELECT 'alert_rule', count(*) FROM alert_rule
    UNION ALL SELECT 'alert', count(*) FROM alert
    UNION ALL SELECT 'alert_evidence', count(*) FROM alert_evidence
    UNION ALL SELECT 'alert_status_history', count(*) FROM alert_status_history
    UNION ALL SELECT 'clinical_review', count(*) FROM clinical_review
    UNION ALL SELECT 'clinical_note', count(*) FROM clinical_note
    UNION ALL SELECT 'follow_up', count(*) FROM follow_up
    UNION ALL SELECT 'notification', count(*) FROM notification
) AS counts
ORDER BY table_name;

SELECT 'PASS: synthetic data counts and relationship checks completed' AS validation_result;
