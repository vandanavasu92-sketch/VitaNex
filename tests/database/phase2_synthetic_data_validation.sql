-- Read-only validation for the complete VitaNex synthetic demo dataset.
-- Run after the core and clinical seed transactions commit, before any runtime writes.
\set ON_ERROR_STOP on
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path = public, pg_catalog;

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

END $$;

\echo Checking clinical seed coverage, evidence, lifecycle, and notifications
DO $$
DECLARE
    seed_at timestamptz;
    seed_timestamps bigint;
    mismatches text;
BEGIN
    -- All rules use the seed transaction's CURRENT_TIMESTAMP, which is
    -- also the cutoff for eligible readings and upcoming occurrences.
    SELECT min(created_at), count(DISTINCT created_at)
    INTO seed_at, seed_timestamps
    FROM alert_rule;
    IF seed_timestamps <> 1 OR seed_at > CURRENT_TIMESTAMP THEN
        RAISE EXCEPTION 'Expected one past clinical seed transaction timestamp';
    END IF;

    WITH scheduled_rules AS (
        SELECT s.plan_id, s.vital_type_id,
               row_number() OVER (ORDER BY s.plan_id, s.vital_type_id, s.schedule_id) AS position
        FROM monitoring_schedule s JOIN monitoring_plan p USING (plan_id)
        WHERE s.vital_type_id BETWEEN 1 AND 7 AND s.schedule_status = 'ACTIVE' AND p.status = 'ACTIVE'
        ORDER BY s.plan_id, s.vital_type_id, s.schedule_id
        LIMIT 7200
    ), expected_rules AS (
        SELECT plan_id, vital_type_id,
               CASE WHEN vital_type_id = 1 THEN CASE WHEN position % 2 = 0 THEN 'SYSTOLIC' ELSE 'DIASTOLIC' END END AS component,
               (ARRAY[55,45,90,65,35,35,8])[vital_type_id] AS low,
               (ARRAY[180,120,100,250,39,250,30])[vital_type_id] AS high,
               CASE WHEN position % 20 = 0 THEN 'CRITICAL' WHEN position % 5 = 0 THEN 'HIGH'
                    WHEN position % 2 = 0 THEN 'MEDIUM' ELSE 'LOW' END AS severity,
               CASE WHEN position % 20 = 0 THEN 30 ELSE 120 END AS escalation
        FROM scheduled_rules
    ), qualifying AS MATERIALIZED (
        SELECT p.patient_id, p.clinician_id, r.rule_id, r.vital_type_id, r.severity,
               q.reading_id, q.recorded_at, q.observed_value,
               row_number() OVER (PARTITION BY r.rule_id ORDER BY q.recorded_at, q.reading_id) AS evidence_position
        FROM alert_rule r JOIN monitoring_plan p USING (plan_id)
        CROSS JOIN LATERAL (
            SELECT v.reading_id, v.recorded_at, value.observed_value
            FROM vital_reading v LEFT JOIN blood_pressure_detail bp USING (reading_id)
            CROSS JOIN LATERAL (VALUES (CASE r.measured_component
                WHEN 'SYSTOLIC' THEN bp.systolic WHEN 'DIASTOLIC' THEN bp.diastolic
                ELSE v.numeric_value END)) AS value(observed_value)
            WHERE v.patient_id = p.patient_id AND v.vital_type_id = r.vital_type_id
              AND v.quality_status = 'VALID' AND v.recorded_at <= seed_at
              AND (value.observed_value < r.low_limit OR value.observed_value > r.high_limit)
              AND (r.context_type IS NULL OR EXISTS (
                  SELECT FROM reading_context c WHERE c.reading_id = v.reading_id
                    AND c.context_type = r.context_type AND c.context_value = r.context_value
              ))
            ORDER BY v.recorded_at, v.reading_id LIMIT 2
        ) q
        WHERE r.enabled AND r.rule_type = 'THRESHOLD'
    ), expected_alerts AS MATERIALIZED (
        SELECT * FROM qualifying WHERE evidence_position = 1
        ORDER BY patient_id, rule_id LIMIT 3000
    ), episodes AS MATERIALIZED (
        SELECT a.alert_id, a.patient_id, a.clinician_id, a.severity, a.triggered_at,
               row_number() OVER (ORDER BY a.alert_id) AS position
        FROM alert a
    ), expected_evidence AS (
        SELECT a.alert_id, q.*,
               row_number() OVER (PARTITION BY q.evidence_position ORDER BY a.alert_id) AS position_rank
        FROM expected_alerts first
        JOIN qualifying q USING (patient_id, rule_id)
        JOIN alert a ON a.primary_rule_id = first.rule_id AND a.patient_id = first.patient_id
    ), expected_reviews AS (
        SELECT e.*,
               CASE position % 5 WHEN 0 THEN 'FOLLOW_UP_REQUIRED' WHEN 1 THEN 'CONTINUE_MONITORING'
                    WHEN 2 THEN 'PATIENT_CONTACTED' WHEN 3 THEN 'NO_ACTION_NEEDED' ELSE 'FALSE_ALARM' END AS outcome
        FROM episodes e WHERE position <= 1200
    ), upcoming AS (
        SELECT o.occurrence_id, p.patient_id
        FROM scheduled_reading_occurrence o
        JOIN monitoring_schedule s USING (schedule_id)
        JOIN monitoring_plan p USING (plan_id)
        WHERE o.status = 'PENDING' AND o.due_at >= seed_at AND o.due_at >= s.effective_from
          AND s.schedule_status = 'ACTIVE' AND p.status = 'ACTIVE'
          AND (o.due_at AT TIME ZONE 'UTC')::date >= p.start_date
          AND (p.end_date IS NULL OR (o.due_at AT TIME ZONE 'UTC')::date <= p.end_date)
        ORDER BY o.due_at, o.occurrence_id LIMIT 4200
    ), expected_notifications AS (
        SELECT e.patient_id, recipients.patient_id AS recipient_patient_id, recipients.clinician_id AS recipient_clinician_id,
               'CLINICAL_ALERT' AS kind,
               CASE e.severity WHEN 'CRITICAL' THEN 'URGENT' WHEN 'HIGH' THEN 'HIGH' ELSE 'NORMAL' END AS priority,
               e.alert_id, NULL::bigint AS followup_id, NULL::bigint AS occurrence_id
        FROM episodes e CROSS JOIN LATERAL (VALUES (e.patient_id,NULL::bigint), (NULL::bigint,e.clinician_id)) recipients(patient_id,clinician_id)
        UNION ALL
        SELECT f.patient_id, recipients.patient_id, recipients.clinician_id, 'FOLLOWUP_DUE', 'NORMAL', NULL, f.followup_id, NULL
        FROM follow_up f CROSS JOIN LATERAL (VALUES (f.patient_id,NULL::bigint), (NULL::bigint,f.clinician_id)) recipients(patient_id,clinician_id)
        UNION ALL
        SELECT u.patient_id, u.patient_id, NULL, 'UPCOMING_READING', 'LOW', NULL, NULL, u.occurrence_id
        FROM upcoming u
    ), expected(table_name, signature) AS (
        -- Compare the multiset of contract fields, excluding generated surrogate IDs.
        SELECT 'alert_rule', to_jsonb(ROW(plan_id, vital_type_id, 'THRESHOLD'::text, component, low, high,
            severity, escalation, true, NULL::text, NULL::text, NULL::jsonb, NULL::interval))
        FROM expected_rules
        UNION ALL
        SELECT 'alert', to_jsonb(ROW(patient_id, clinician_id, rule_id, vital_type_id, severity, recorded_at, recorded_at))
        FROM expected_alerts
        UNION ALL
        SELECT 'alert_evidence', to_jsonb(ROW(alert_id, reading_id, rule_id, 'THRESHOLD'::text, observed_value,
            NULL::numeric, NULL::numeric, recorded_at,
            jsonb_build_object('demo',true,'source_reading_id',reading_id,'supporting_reading',evidence_position=2)))
        FROM expected_evidence WHERE evidence_position = 1 OR position_rank <= 1800
        UNION ALL
        SELECT 'alert_status_history', to_jsonb(ROW(alert_id, NULL::text, 'NEW'::text, triggered_at, 'SYSTEM'::text, NULL::bigint))
        FROM episodes
        UNION ALL
        SELECT 'alert_status_history', to_jsonb(ROW(alert_id, 'NEW'::text, 'ACKNOWLEDGED'::text,
            triggered_at + interval '1 minute', 'CLINICIAN'::text, clinician_id))
        FROM episodes
        UNION ALL
        SELECT 'alert_status_history', to_jsonb(ROW(alert_id, 'ACKNOWLEDGED'::text, 'IN_REVIEW'::text,
            triggered_at + interval '2 minutes', 'CLINICIAN'::text, clinician_id))
        FROM episodes WHERE position <= 720
        UNION ALL
        SELECT 'alert_status', to_jsonb(ROW(alert_id, CASE WHEN position <= 720 THEN 'IN_REVIEW' ELSE 'ACKNOWLEDGED' END,
            triggered_at + interval '1 minute', NULL::timestamptz))
        FROM episodes
        UNION ALL
        SELECT 'clinical_review', to_jsonb(ROW(alert_id, clinician_id, seed_at, outcome))
        FROM expected_reviews
        UNION ALL
        SELECT 'clinical_note', to_jsonb(ROW(e.patient_id, e.clinician_id, r.review_id,
            CASE e.position % 4 WHEN 0 THEN 'ASSESSMENT' WHEN 1 THEN 'PLAN' WHEN 2 THEN 'OBSERVATION' ELSE 'GENERAL' END,
            jsonb_build_object('demo',true,'source','clinical_demo_data'), seed_at))
        FROM expected_reviews e JOIN clinical_review r USING (alert_id) WHERE e.position <= 900
        UNION ALL
        SELECT 'follow_up', to_jsonb(ROW(e.patient_id, e.clinician_id, r.review_id,
            CASE e.position % 6 WHEN 0 THEN 'PATIENT_CALL' WHEN 1 THEN 'REMEASURE' WHEN 2 THEN 'MEDICATION_REVIEW'
                 WHEN 3 THEN 'APPOINTMENT' WHEN 4 THEN 'DEVICE_CHECK' ELSE 'OTHER' END,
            seed_at, seed_at + make_interval(days => (e.position % 14)::int), 'OPEN'::text, NULL::timestamptz))
        FROM expected_reviews e JOIN clinical_review r USING (alert_id)
        UNION ALL
        SELECT 'notification', to_jsonb(ROW(patient_id, recipient_patient_id, recipient_clinician_id, kind, priority,
            alert_id, followup_id, occurrence_id, NULL::bigint, 'PENDING'::text, seed_at, NULL::timestamptz, NULL::timestamptz))
        FROM expected_notifications
    ), actual(table_name, signature) AS (
        SELECT 'alert_rule', to_jsonb(ROW(plan_id, vital_type_id, rule_type, measured_component, low_limit, high_limit,
            severity, escalation_delay_minutes, enabled, context_type, context_value, rule_parameters, evaluation_window))
        FROM alert_rule
        UNION ALL
        SELECT 'alert', to_jsonb(ROW(patient_id, clinician_id, primary_rule_id, vital_type_id, severity, triggered_at, last_triggered_at))
        FROM alert
        UNION ALL
        SELECT 'alert_evidence', to_jsonb(ROW(alert_id, reading_id, rule_id, evidence_type, observed_value,
            baseline_value, deviation_value, evaluated_at, evidence_details))
        FROM alert_evidence
        UNION ALL
        SELECT 'alert_status_history', to_jsonb(ROW(alert_id, previous_status, new_status, changed_at,
            changed_by_actor_type, changed_by_clinician_id))
        FROM alert_status_history
        UNION ALL
        SELECT 'alert_status', to_jsonb(ROW(alert_id, status, acknowledged_at, resolved_at))
        FROM alert
        UNION ALL
        SELECT 'clinical_review', to_jsonb(ROW(alert_id, clinician_id, reviewed_at, review_outcome))
        FROM clinical_review
        UNION ALL
        SELECT 'clinical_note', to_jsonb(ROW(patient_id, clinician_id, review_id, note_type, note_details, created_at))
        FROM clinical_note
        UNION ALL
        SELECT 'follow_up', to_jsonb(ROW(patient_id, clinician_id, review_id, followup_type, assigned_at, due_at, status, completed_at))
        FROM follow_up
        UNION ALL
        SELECT 'notification', to_jsonb(ROW(patient_id, recipient_patient_id, recipient_clinician_id, notification_type, priority,
            alert_id, followup_id, occurrence_id, device_event_id, status, created_at, sent_at, read_at))
        FROM notification
    ), differences AS (
        SELECT table_name, 'missing' AS kind FROM (SELECT * FROM expected EXCEPT ALL SELECT * FROM actual) missing
        UNION ALL
        SELECT table_name, 'unexpected' AS kind FROM (SELECT * FROM actual EXCEPT ALL SELECT * FROM expected) unexpected
    ), problems AS (
        SELECT table_name, kind, count(*) AS count FROM differences GROUP BY table_name, kind
    )
    SELECT string_agg(format('%s %s %s row(s)', table_name, kind, count), '; ' ORDER BY table_name, kind)
    INTO mismatches FROM problems;

    IF mismatches IS NOT NULL THEN
        RAISE EXCEPTION 'Clinical seed validation failed: %', mismatches;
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

ROLLBACK;
