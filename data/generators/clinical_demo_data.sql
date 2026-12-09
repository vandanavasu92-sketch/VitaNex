-- VitaNex clinical demo-data generator (additive; does not create or alter tables).
-- Run only after the full VitaNex schema and core monitoring data have been loaded.
-- Uses the existing clinical tables; this script does not create or alter tables.
-- Seed 7,200 alert rules. Clinical event totals depend on qualifying readings.
-- Keep the existing row caps for alerts, reviews, notes and reminders.
-- Safe to run once on a clean demo database. It refuses to run if clinical rows exist.
\set ON_ERROR_STOP on
\timing on

SELECT clock_timestamp() AS clinical_load_started_at \gset

BEGIN;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM alert_rule)
     OR EXISTS (SELECT 1 FROM alert)
     OR EXISTS (SELECT 1 FROM alert_evidence)
     OR EXISTS (SELECT 1 FROM alert_status_history)
     OR EXISTS (SELECT 1 FROM clinical_review)
     OR EXISTS (SELECT 1 FROM clinical_note)
     OR EXISTS (SELECT 1 FROM follow_up)
     OR EXISTS (SELECT 1 FROM notification) THEN
    RAISE EXCEPTION 'Clinical demo data already exists; refusing to duplicate it';
  END IF;
  IF (SELECT count(*) FROM patient) < 3000 THEN
    RAISE EXCEPTION 'Expected at least 3,000 loaded patients';
  END IF;
  IF (SELECT count(*) FROM vital_reading WHERE quality_status='VALID' AND vital_type_id BETWEEN 1 AND 7) < 3000 THEN
    RAISE EXCEPTION 'Expected at least 3,000 VALID clinical vital readings';
  END IF;
END $$;

-- 1) 7,200 rules, tied to existing active monitoring plans and scheduled clinical vital types.
WITH candidates AS (
  SELECT DISTINCT s.plan_id, s.vital_type_id,
         row_number() OVER (ORDER BY s.plan_id, s.vital_type_id, s.schedule_id) AS rn
  FROM monitoring_schedule s
  JOIN monitoring_plan p ON p.plan_id=s.plan_id AND p.status='ACTIVE'
  WHERE s.vital_type_id BETWEEN 1 AND 7 AND s.schedule_status='ACTIVE'
), selected AS (
  SELECT * FROM candidates WHERE rn <= 7200
)
INSERT INTO alert_rule(plan_id, vital_type_id, rule_type, measured_component,
                       low_limit, high_limit, severity, escalation_delay_minutes, enabled)
SELECT plan_id, vital_type_id, 'THRESHOLD',
       CASE WHEN vital_type_id=1 THEN CASE WHEN rn % 2=0 THEN 'SYSTOLIC' ELSE 'DIASTOLIC' END ELSE NULL END,
       CASE vital_type_id WHEN 1 THEN 55 WHEN 2 THEN 45 WHEN 3 THEN 90 WHEN 4 THEN 65
            WHEN 5 THEN 35.0 WHEN 6 THEN 35 WHEN 7 THEN 8 END,
       CASE vital_type_id WHEN 1 THEN 180 WHEN 2 THEN 120 WHEN 3 THEN 100 WHEN 4 THEN 250
            WHEN 5 THEN 39.0 WHEN 6 THEN 250 WHEN 7 THEN 30 END,
       CASE WHEN rn % 20=0 THEN 'CRITICAL' WHEN rn % 5=0 THEN 'HIGH'
            WHEN rn % 2=0 THEN 'MEDIUM' ELSE 'LOW' END,
       CASE WHEN rn % 20=0 THEN 30 ELSE 120 END,
       TRUE
FROM selected;

DO $$ BEGIN
  IF (SELECT count(*) FROM alert_rule) <> 7200 THEN
    RAISE EXCEPTION 'Could not create exactly 7,200 alert rules; created %', (SELECT count(*) FROM alert_rule);
  END IF;
END $$;

-- 2) Find only readings that meet the seeded threshold rule. Missing
-- numeric measurements (including HI/LO), wrong contexts and values equal
-- to a boundary cannot trigger a numeric threshold alert.
CREATE TEMP TABLE demo_alert_seed ON COMMIT DROP AS
SELECT p.patient_id, p.clinician_id, r.rule_id, r.vital_type_id,
       qualifying.reading_id, qualifying.recorded_at, qualifying.observed_value,
       qualifying.evidence_position
FROM alert_rule r
JOIN monitoring_plan mp ON mp.plan_id = r.plan_id
JOIN patient p ON p.patient_id = mp.patient_id
JOIN LATERAL (
    SELECT v.reading_id, v.recorded_at, value.observed_value,
           row_number() OVER (ORDER BY v.recorded_at, v.reading_id) AS evidence_position
    FROM vital_reading v
    LEFT JOIN blood_pressure_detail bp ON bp.reading_id = v.reading_id
    CROSS JOIN LATERAL (VALUES (
        CASE WHEN r.measured_component = 'SYSTOLIC' THEN bp.systolic
             WHEN r.measured_component = 'DIASTOLIC' THEN bp.diastolic
             ELSE v.numeric_value END
    )) AS value(observed_value)
    WHERE v.patient_id = p.patient_id AND v.vital_type_id = r.vital_type_id
      AND v.quality_status = 'VALID' AND v.recorded_at <= CURRENT_TIMESTAMP
      AND (value.observed_value < r.low_limit OR value.observed_value > r.high_limit)
      AND (r.context_type IS NULL OR EXISTS (
          SELECT FROM reading_context c WHERE c.reading_id = v.reading_id
            AND c.context_type = r.context_type AND c.context_value = r.context_value
      ))
    ORDER BY v.recorded_at, v.reading_id LIMIT 2
) qualifying ON TRUE
WHERE r.enabled AND r.rule_type = 'THRESHOLD';

INSERT INTO alert(patient_id, vital_type_id, primary_rule_id, clinician_id, severity,
                  status, triggered_at, last_triggered_at)
SELECT s.patient_id, s.vital_type_id, s.rule_id, s.clinician_id, r.severity,
       'NEW', s.recorded_at, s.recorded_at
FROM demo_alert_seed s JOIN alert_rule r ON r.rule_id = s.rule_id
WHERE s.evidence_position = 1
ORDER BY s.patient_id, s.rule_id LIMIT 3000;

-- 3) Store one matching reading per alert and up to 1,800 more matching
-- readings. Both positions use the same rule and measured component.
WITH evidence AS (
    SELECT a.alert_id, s.*,
           row_number() OVER (PARTITION BY s.evidence_position ORDER BY a.alert_id) AS position_rank
    FROM demo_alert_seed s
    JOIN alert a ON a.patient_id = s.patient_id AND a.primary_rule_id = s.rule_id
)
INSERT INTO alert_evidence(alert_id, reading_id, rule_id, evidence_type,
                           observed_value, evidence_details, evaluated_at)
SELECT alert_id, reading_id, rule_id, 'THRESHOLD', observed_value,
       jsonb_build_object('demo', true, 'source_reading_id', reading_id,
                          'supporting_reading', evidence_position = 2),
       recorded_at
FROM evidence
WHERE evidence_position = 1 OR position_rank <= 1800
ORDER BY alert_id, evidence_position;

-- 4) Preserve the usual alert lifecycle for every generated alert.
INSERT INTO alert_status_history(alert_id, previous_status, new_status, changed_at,
                                 changed_by_actor_type, changed_by_clinician_id, change_reason)
SELECT a.alert_id, 'NEW', 'ACKNOWLEDGED', a.triggered_at + interval '1 minute',
       'CLINICIAN', a.clinician_id, 'Synthetic demo acknowledgement'
FROM alert a;

WITH first_alerts AS (
  SELECT alert_id, clinician_id, triggered_at,
         row_number() OVER (ORDER BY alert_id) AS rn
  FROM alert
)
INSERT INTO alert_status_history(alert_id, previous_status, new_status, changed_at,
                                 changed_by_actor_type, changed_by_clinician_id, change_reason)
SELECT alert_id, 'ACKNOWLEDGED', 'IN_REVIEW', triggered_at + interval '2 minutes',
       'CLINICIAN', clinician_id, 'Synthetic demo review started'
FROM first_alerts WHERE rn <= 720;

-- 5) Generate up to 1,200 reviews and follow-ups and 900 notes.
CREATE TEMP TABLE demo_review_seed ON COMMIT DROP AS
SELECT alert_id, patient_id, clinician_id,
       row_number() OVER (ORDER BY alert_id) AS rn
FROM alert;
INSERT INTO clinical_review(alert_id, clinician_id, reviewed_at, review_outcome, review_summary)
SELECT alert_id, clinician_id, now(),
       CASE WHEN rn % 5=0 THEN 'FOLLOW_UP_REQUIRED'
            WHEN rn % 5=1 THEN 'CONTINUE_MONITORING'
            WHEN rn % 5=2 THEN 'PATIENT_CONTACTED'
            WHEN rn % 5=3 THEN 'NO_ACTION_NEEDED'
            ELSE 'FALSE_ALARM' END,
       'Synthetic demo clinical review.'
FROM demo_review_seed WHERE rn <= 1200;

INSERT INTO clinical_note(patient_id, clinician_id, review_id, note_type, note_text, note_details)
SELECT rs.patient_id, rs.clinician_id, cr.review_id,
       CASE WHEN rs.rn % 4=0 THEN 'ASSESSMENT' WHEN rs.rn % 4=1 THEN 'PLAN'
            WHEN rs.rn % 4=2 THEN 'OBSERVATION' ELSE 'GENERAL' END,
       'Synthetic clinical note for workflow demonstration.',
       jsonb_build_object('demo', true, 'source', 'clinical_demo_data')
FROM demo_review_seed rs JOIN clinical_review cr ON cr.alert_id=rs.alert_id
WHERE rs.rn <= 900;

INSERT INTO follow_up(patient_id, clinician_id, review_id, followup_type, description, assigned_at, due_at)
SELECT rs.patient_id, rs.clinician_id, cr.review_id,
       CASE WHEN rs.rn % 6=0 THEN 'PATIENT_CALL' WHEN rs.rn % 6=1 THEN 'REMEASURE'
            WHEN rs.rn % 6=2 THEN 'MEDICATION_REVIEW' WHEN rs.rn % 6=3 THEN 'APPOINTMENT'
            WHEN rs.rn % 6=4 THEN 'DEVICE_CHECK' ELSE 'OTHER' END,
       CASE rs.rn % 6
           WHEN 0 THEN 'A clinician call is listed for follow-up.'
           WHEN 1 THEN 'A repeat measurement is listed for clinician review.'
           WHEN 2 THEN 'A medication review is listed for follow-up.'
           WHEN 3 THEN 'An appointment-related follow-up is listed. Check with your care team for details.'
           WHEN 4 THEN 'A device check is listed for follow-up.'
           ELSE 'A general follow-up is listed. Check with your care team for details.'
       END, now(), now() + ((rs.rn % 14) || ' days')::interval
FROM demo_review_seed rs JOIN clinical_review cr ON cr.alert_id=rs.alert_id
WHERE rs.rn <= 1200;

-- 6) Notify the recorded recipients and use real pending occurrences for
-- upcoming reading reminders.
INSERT INTO notification(patient_id, recipient_patient_id, notification_type, priority,
                         title, message, alert_id)
SELECT a.patient_id, a.patient_id, 'CLINICAL_ALERT',
       CASE a.severity WHEN 'CRITICAL' THEN 'URGENT' WHEN 'HIGH' THEN 'HIGH' ELSE 'NORMAL' END,
       'Clinical alert', 'A clinical alert is available for ' || v.vital_name || '.', a.alert_id
FROM alert a JOIN vital_type v USING (vital_type_id);

INSERT INTO notification(patient_id, recipient_clinician_id, notification_type, priority,
                         title, message, alert_id)
SELECT a.patient_id, a.clinician_id, 'CLINICAL_ALERT',
       CASE a.severity WHEN 'CRITICAL' THEN 'URGENT' WHEN 'HIGH' THEN 'HIGH' ELSE 'NORMAL' END,
       'Patient clinical alert', 'A patient has a clinical alert requiring review.', a.alert_id
FROM alert a;

INSERT INTO notification(patient_id, recipient_patient_id, notification_type, priority,
                         title, message, followup_id)
SELECT f.patient_id, f.patient_id, 'FOLLOWUP_DUE', 'NORMAL',
       'Follow-up assigned', f.description, f.followup_id
FROM follow_up f;

INSERT INTO notification(patient_id, recipient_clinician_id, notification_type, priority,
                         title, message, followup_id)
SELECT f.patient_id, f.clinician_id, 'FOLLOWUP_DUE', 'NORMAL',
       'Follow-up assigned', 'A follow-up task has been assigned to your patient.', f.followup_id
FROM follow_up f;

INSERT INTO notification(patient_id, recipient_patient_id, notification_type, priority,
                         title, message, occurrence_id)
SELECT p.patient_id, p.patient_id, 'UPCOMING_READING', 'LOW',
       'Upcoming reading reminder', v.vital_name || ' is scheduled.', o.occurrence_id
FROM scheduled_reading_occurrence o
JOIN monitoring_schedule s USING (schedule_id)
JOIN monitoring_plan p USING (plan_id)
JOIN vital_type v USING (vital_type_id)
WHERE o.status = 'PENDING' AND o.due_at >= CURRENT_TIMESTAMP
  AND s.schedule_status = 'ACTIVE' AND p.status = 'ACTIVE'
  AND (o.due_at AT TIME ZONE 'UTC')::date >= p.start_date
  AND (p.end_date IS NULL OR (o.due_at AT TIME ZONE 'UTC')::date <= p.end_date)
  AND o.due_at >= s.effective_from
  AND NOT EXISTS (
      SELECT 1 FROM notification n
      WHERE n.occurrence_id = o.occurrence_id AND n.notification_type = 'UPCOMING_READING'
        AND n.recipient_patient_id = p.patient_id
  )
ORDER BY o.due_at, o.occurrence_id LIMIT 4200
ON CONFLICT DO NOTHING;

DO $$
DECLARE counts record;
BEGIN
  SELECT (SELECT count(*) FROM alert_rule) AS rules,
         (SELECT count(*) FROM alert) AS alerts,
         (SELECT count(*) FROM alert_evidence) AS evidence,
         (SELECT count(*) FROM alert_status_history) AS history,
         (SELECT count(*) FROM clinical_review) AS reviews,
         (SELECT count(*) FROM clinical_note) AS notes,
         (SELECT count(*) FROM follow_up) AS followups,
         (SELECT count(*) FROM notification) AS notifications
  INTO counts;
  IF EXISTS (SELECT FROM alert a WHERE NOT EXISTS (
      SELECT FROM alert_evidence e WHERE e.alert_id = a.alert_id
  )) THEN
    RAISE EXCEPTION 'Seeded alert is missing qualifying evidence';
  END IF;
  RAISE NOTICE 'Clinical demo rows: rules %, alerts %, evidence %, history %, reviews %, notes %, follow-ups %, notifications %',
    counts.rules, counts.alerts, counts.evidence, counts.history, counts.reviews,
    counts.notes, counts.followups, counts.notifications;
END $$;
COMMIT;

SELECT round(
    extract(epoch FROM clock_timestamp() -
        :'clinical_load_started_at'::timestamptz),
    3
) AS clinical_load_seconds;
