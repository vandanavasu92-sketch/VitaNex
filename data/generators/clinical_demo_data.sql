-- VitaNex clinical demo-data generator (additive; does not create or alter tables).
-- Run only after the full VitaNex schema and core monitoring data have been loaded.
-- Uses the existing clinical tables; this script does not create or alter tables.
-- Intended targets: alert_rule 7,200; alert 3,000; alert_evidence 4,800;
-- alert_status_history 6,720; clinical_review 1,200; clinical_note 900;
-- follow_up 1,200; notification 12,600.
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

-- 2) Select one valid reading per patient/rule pair and create exactly 3,000 alerts.
CREATE TEMP TABLE demo_alert_seed ON COMMIT DROP AS
WITH candidates AS (
  SELECT r.rule_id, r.vital_type_id, p.patient_id, p.clinician_id,
         vr.reading_id, vr.recorded_at,
         row_number() OVER (PARTITION BY p.patient_id, r.rule_id ORDER BY vr.recorded_at, vr.reading_id) AS per_pair
  FROM alert_rule r
  JOIN monitoring_plan mp ON mp.plan_id=r.plan_id
  JOIN patient p ON p.patient_id=mp.patient_id
  JOIN LATERAL (
    SELECT reading_id, recorded_at FROM vital_reading v
    WHERE v.patient_id=p.patient_id AND v.vital_type_id=r.vital_type_id AND v.quality_status='VALID'
    ORDER BY recorded_at, reading_id LIMIT 1
  ) vr ON TRUE
), distinct_pairs AS (
  SELECT *, row_number() OVER (ORDER BY patient_id, rule_id) AS rn
  FROM candidates WHERE per_pair=1
)
SELECT * FROM distinct_pairs WHERE rn <= 3000;

DO $$ BEGIN
  IF (SELECT count(*) FROM demo_alert_seed) <> 3000 THEN
    RAISE EXCEPTION 'Could not find 3,000 patient/rule/reading combinations; found %', (SELECT count(*) FROM demo_alert_seed);
  END IF;
END $$;

INSERT INTO alert(patient_id, vital_type_id, primary_rule_id, clinician_id, severity,
                  status, triggered_at, last_triggered_at)
SELECT s.patient_id, s.vital_type_id, s.rule_id, s.clinician_id, r.severity,
       'NEW', s.recorded_at, s.recorded_at
FROM demo_alert_seed s JOIN alert_rule r ON r.rule_id=s.rule_id;

-- 3) 4,800 evidence rows: one matching reading for every alert plus a second reading
-- for 1,800 alerts. The query checks availability rather than inventing reading IDs.
INSERT INTO alert_evidence(alert_id, reading_id, rule_id, evidence_type,
                           observed_value, evidence_details, evaluated_at)
SELECT a.alert_id, s.reading_id, s.rule_id, 'THRESHOLD',
       CASE
         WHEN s.vital_type_id = 1 AND r.measured_component = 'SYSTOLIC'
           THEN bp.systolic::NUMERIC(10,2)
         WHEN s.vital_type_id = 1 AND r.measured_component = 'DIASTOLIC'
           THEN bp.diastolic::NUMERIC(10,2)
         ELSE vr.numeric_value
       END,
       jsonb_build_object('demo', true, 'source_reading_id', s.reading_id),
       s.recorded_at
FROM demo_alert_seed s
JOIN alert a ON a.patient_id=s.patient_id AND a.primary_rule_id=s.rule_id
JOIN alert_rule r ON r.rule_id=s.rule_id
JOIN vital_reading vr ON vr.reading_id=s.reading_id
LEFT JOIN blood_pressure_detail bp ON bp.reading_id=s.reading_id;

WITH second_readings AS (
    SELECT a.alert_id, s.patient_id, s.vital_type_id, s.rule_id,
           r.measured_component,
           v.reading_id, v.numeric_value, v.recorded_at,
           row_number() OVER (ORDER BY a.alert_id) AS rn
    FROM demo_alert_seed s
    JOIN alert a ON a.patient_id=s.patient_id AND a.primary_rule_id=s.rule_id
    JOIN alert_rule r ON r.rule_id=s.rule_id
    JOIN LATERAL (
        SELECT reading_id, numeric_value, recorded_at
        FROM vital_reading v
        WHERE v.patient_id=s.patient_id
          AND v.vital_type_id=s.vital_type_id
          AND v.quality_status='VALID'
          AND v.reading_id<>s.reading_id
        ORDER BY v.recorded_at, v.reading_id
        LIMIT 1
    ) v ON TRUE
)
INSERT INTO alert_evidence(
    alert_id, reading_id, rule_id, evidence_type,
    observed_value, evidence_details, evaluated_at
)
SELECT sr.alert_id, sr.reading_id, sr.rule_id, 'THRESHOLD',
       CASE
           WHEN sr.vital_type_id = 1
                AND sr.measured_component = 'SYSTOLIC'
               THEN bp.systolic::NUMERIC(10,2)
           WHEN sr.vital_type_id = 1
                AND sr.measured_component = 'DIASTOLIC'
               THEN bp.diastolic::NUMERIC(10,2)
           ELSE sr.numeric_value
       END,
       jsonb_build_object('demo', true, 'supporting_reading', true),
       sr.recorded_at
FROM second_readings sr
LEFT JOIN blood_pressure_detail bp ON bp.reading_id=sr.reading_id
WHERE sr.rn <= 1800;

DO $$ BEGIN
  IF (SELECT count(*) FROM alert_evidence) <> 4800 THEN
    RAISE EXCEPTION 'Could not create exactly 4,800 evidence rows; created %', (SELECT count(*) FROM alert_evidence);
  END IF;
END $$;

-- 4) The alert INSERT trigger already created 3,000 initial NEW history rows.
-- Add 3,000 ACKNOWLEDGED transitions and 720 IN_REVIEW transitions = 6,720 total.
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

-- 5) 1,200 reviews, 900 notes, 1,200 follow-ups.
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
       'Synthetic follow-up task for demonstration.', now(), now() + ((rs.rn % 14) || ' days')::interval
FROM demo_review_seed rs JOIN clinical_review cr ON cr.alert_id=rs.alert_id
WHERE rs.rn <= 1200;

-- 6) 12,600 notifications: alert recipients (6,000), follow-up recipients (2,400),
-- and source-free upcoming-reading reminders (4,200).
INSERT INTO notification(patient_id, recipient_patient_id, notification_type, priority,
                         title, message, alert_id)
SELECT a.patient_id, a.patient_id, 'CLINICAL_ALERT',
       CASE a.severity WHEN 'CRITICAL' THEN 'URGENT' WHEN 'HIGH' THEN 'HIGH' ELSE 'NORMAL' END,
       'Clinical alert', 'A new clinical alert is available in VitaNex.', a.alert_id
FROM alert a;

INSERT INTO notification(patient_id, recipient_clinician_id, notification_type, priority,
                         title, message, alert_id)
SELECT a.patient_id, a.clinician_id, 'CLINICAL_ALERT',
       CASE a.severity WHEN 'CRITICAL' THEN 'URGENT' WHEN 'HIGH' THEN 'HIGH' ELSE 'NORMAL' END,
       'Patient clinical alert', 'A patient has a clinical alert requiring review.', a.alert_id
FROM alert a;

INSERT INTO notification(patient_id, recipient_patient_id, notification_type, priority,
                         title, message, followup_id)
SELECT f.patient_id, f.patient_id, 'FOLLOWUP_DUE', 'NORMAL',
       'Follow-up assigned', 'A clinician has assigned you a follow-up task.', f.followup_id
FROM follow_up f;

INSERT INTO notification(patient_id, recipient_clinician_id, notification_type, priority,
                         title, message, followup_id)
SELECT f.patient_id, f.clinician_id, 'FOLLOWUP_DUE', 'NORMAL',
       'Follow-up assigned', 'A follow-up task has been assigned to your patient.', f.followup_id
FROM follow_up f;

WITH patients AS (
  SELECT patient_id, row_number() OVER (ORDER BY patient_id) AS rn, count(*) OVER () AS total
  FROM patient
), reminder_targets AS (
  SELECT g.n, p.patient_id
  FROM generate_series(1, 4200) AS g(n)
  JOIN patients p ON p.rn = ((g.n - 1) % p.total) + 1
)
INSERT INTO notification(patient_id, recipient_patient_id, notification_type, priority, title, message)
SELECT patient_id, patient_id, 'UPCOMING_READING', 'LOW',
       'Upcoming reading reminder', 'Please complete your next scheduled reading.'
FROM reminder_targets;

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
  IF counts.rules<>7200 OR counts.alerts<>3000 OR counts.evidence<>4800
     OR counts.history<>6720 OR counts.reviews<>1200 OR counts.notes<>900
     OR counts.followups<>1200 OR counts.notifications<>12600 THEN
    RAISE EXCEPTION 'Clinical target counts not met: %', row_to_json(counts);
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