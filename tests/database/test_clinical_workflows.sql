-- VitaNex clinical workflow verification tests.
-- Run on a FRESH, fully integrated test database AFTER all database schema and security scripts are installed:
--   psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex_test -f tests/database/test_clinical_workflows.sql
-- It creates its own sample rows (clinicians 1-2, patients 1-3) - never run it on a database with real data.
-- Safety guard: this test inserts its own sample rows with fixed IDs, so it must run once on an EMPTY test database.
\set ON_ERROR_STOP on
DO $$ BEGIN
 IF (SELECT count(*) FROM clinician) > 0 OR (SELECT count(*) FROM patient) > 0 THEN
  RAISE EXCEPTION 'STOP: this database already contains data. Rebuild vitanex_test from scratch, then run this test once.';
 END IF;
END $$;
\set ON_ERROR_STOP off
CREATE TEMP TABLE results(n serial, name text, outcome text);
CREATE FUNCTION pg_temp.expect_fail(name text, stmt text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN BEGIN EXECUTE stmt; INSERT INTO results(name,outcome) VALUES (name,'FAIL (bad data accepted)');
 EXCEPTION WHEN OTHERS THEN INSERT INTO results(name,outcome) VALUES (name,'PASS (rejected)'); END; END $$;
CREATE FUNCTION pg_temp.expect_ok(name text, stmt text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN BEGIN EXECUTE stmt; INSERT INTO results(name,outcome) VALUES (name,'PASS (accepted)');
 EXCEPTION WHEN OTHERS THEN INSERT INTO results(name,outcome) VALUES (name,'FAIL: '||left(SQLERRM,70)); END; END $$;
-- run one scalar query as a database role with an app identity; compare with the expected value
CREATE FUNCTION pg_temp.as_role(name text, r text, pid bigint, cid bigint, q text, expected text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE res text;
BEGIN
 BEGIN
  EXECUTE format('SET LOCAL ROLE %I', r);
  PERFORM set_config('app.patient_id', coalesce(pid::text,''), true);
  PERFORM set_config('app.clinician_id', coalesce(cid::text,''), true);
  EXECUTE q INTO res; RESET ROLE;
 EXCEPTION WHEN OTHERS THEN RESET ROLE; res := 'ERR';
 END;
 INSERT INTO results(name,outcome) VALUES (name, CASE WHEN res = expected THEN 'PASS ('||res||')' ELSE 'FAIL: got '||coalesce(res,'null')||', expected '||expected END);
END $$;

-- ===== sample data =====
INSERT INTO clinician(first_name,last_name,email) VALUES ('Ann','Lee','c1@x.org'),('Bo','Kim','c2@x.org');
INSERT INTO patient(clinician_id,first_name,last_name,date_of_birth,email) VALUES (1,'P1','One','1970-01-01','p1@x.org'),(1,'P2','Two','1980-01-01','p2@x.org'),(2,'P3','Three','1990-01-01','p3@x.org');
INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date) VALUES (1,1,'plan1','2026-10-01'),(2,1,'plan2','2026-10-01'),(3,2,'plan3','2026-10-01');
INSERT INTO monitoring_schedule(plan_id,vital_type_id,frequency_type,scheduled_time,expected_source) VALUES (1,3,'DAILY','09:00','MANUAL'),(2,3,'DAILY','09:00','MANUAL');
INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status) VALUES
 (1,3,88,'2026-10-10 08:00','2026-10-10 08:00','MANUAL','VALID'),   -- reading 1: patient 1 SpO2 valid
 (1,3,0,'2026-10-10 09:00','2026-10-10 09:00','MANUAL','INVALID'),  -- reading 2: patient 1 SpO2 invalid
 (2,3,90,'2026-10-10 08:00','2026-10-10 08:00','MANUAL','VALID'),   -- reading 3: patient 2
 (1,2,72,'2026-10-10 08:00','2026-10-10 08:00','MANUAL','VALID');   -- reading 4: patient 1 heart rate
INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,low_limit,severity,escalation_delay_minutes) VALUES (1,3,'THRESHOLD',92,'CRITICAL',30),(2,3,'THRESHOLD',92,'HIGH',30),(3,3,'THRESHOLD',92,'HIGH',30);
INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at) VALUES (1,3,1,1,'CRITICAL','2026-10-10 08:01','2026-10-10 08:01'),(3,3,3,2,'HIGH','2026-10-10 08:01','2026-10-10 08:01');
INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at) VALUES (1,1,1,'THRESHOLD',88,'2026-10-10 08:01');
INSERT INTO clinical_review(alert_id,clinician_id,reviewed_at,review_outcome) VALUES (1,1,'2026-10-10 08:30','FOLLOW_UP_REQUIRED'),(2,2,'2026-10-10 08:30','FALSE_ALARM');
INSERT INTO clinical_note(patient_id,clinician_id,review_id,note_type,note_text,note_details) VALUES (1,1,1,'ASSESSMENT','SpO2 low','{"symptoms":["breathless"]}');
INSERT INTO follow_up(patient_id,clinician_id,review_id,followup_type,description,due_at) VALUES (1,1,1,'REMEASURE','Repeat SpO2 reading',now()+interval '1 day');
INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at) VALUES (1,'2026-10-10 09:00','2026-10-10 09:30'),(1,'2026-10-11 09:00','2026-10-11 09:30');
INSERT INTO notification(patient_id,recipient_patient_id,notification_type,title,message,status,sent_at) VALUES (1,1,'UPCOMING_READING','SpO2 due','Please measure','SENT','2026-10-10 07:00');
INSERT INTO notification(patient_id,recipient_clinician_id,notification_type,title,message,alert_id) VALUES (1,1,'CLINICAL_ALERT','Alert 1','Low SpO2',1),(3,2,'CLINICAL_ALERT','Alert 2','Low SpO2',2);

-- ===== 1. tables, constraints, triggers =====
SELECT pg_temp.expect_ok('alert received an automatic initial NEW history row', $$SELECT 1/(SELECT count(*) FROM alert_status_history WHERE alert_id=1 AND new_status='NEW' AND changed_by_actor_type='SYSTEM')$$);
SELECT pg_temp.expect_fail('duplicate open alert for same patient and rule', $$INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at) VALUES (1,3,1,1,'HIGH','2026-10-10 09:00','2026-10-10 09:00')$$);
SELECT pg_temp.expect_fail('alert with the wrong clinician', $$INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at) VALUES (2,3,2,2,'HIGH','2026-10-10 09:00','2026-10-10 09:00')$$);
SELECT pg_temp.expect_fail('alert whose rule belongs to another patient', $$INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at) VALUES (2,3,1,1,'HIGH','2026-10-10 09:00','2026-10-10 09:00')$$);
SELECT pg_temp.expect_fail('alert rule vital type differs from alert vital type', $$INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at) VALUES (2,2,2,1,'HIGH','2026-10-10 09:00','2026-10-10 09:00')$$);
SELECT pg_temp.expect_fail('alert rule on steps (informational type)', $$INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,high_limit,severity) VALUES (1,8,'THRESHOLD',9000,'LOW')$$);
SELECT pg_temp.expect_fail('BP rule without systolic/diastolic component', $$INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,high_limit,severity) VALUES (1,1,'THRESHOLD',140,'HIGH')$$);
SELECT pg_temp.expect_fail('rule context invalid for vital type', $$INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,high_limit,severity,context_type,context_value) VALUES (1,5,'THRESHOLD',38,'MEDIUM','POSTURE','SEATED')$$);
SELECT pg_temp.expect_ok('rule context valid for vital type', $$INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,high_limit,severity,context_type,context_value) VALUES (1,5,'THRESHOLD',38,'MEDIUM','MEASUREMENT_SITE','ORAL')$$);
SELECT pg_temp.expect_fail('trend rule without parameters', $$INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,severity) VALUES (1,2,'TREND_CONSECUTIVE','LOW')$$);
SELECT pg_temp.expect_fail('evidence uses an INVALID reading', $$INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,evaluated_at) VALUES (1,2,1,'THRESHOLD','2026-10-10 08:02')$$);
SELECT pg_temp.expect_fail('evidence uses another patient''s reading', $$INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,evaluated_at) VALUES (1,3,1,'THRESHOLD','2026-10-10 08:02')$$);
SELECT pg_temp.expect_fail('evidence uses a different vital type', $$INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,evaluated_at) VALUES (1,4,1,'THRESHOLD','2026-10-10 08:02')$$);
SELECT pg_temp.expect_fail('duplicate evidence reading for same alert and rule', $$INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,evaluated_at) VALUES (1,1,1,'THRESHOLD','2026-10-10 08:05')$$);
SELECT pg_temp.expect_fail('BASELINE evidence without values', $$INSERT INTO alert_evidence(alert_id,rule_id,evidence_type,evaluated_at) VALUES (1,1,'BASELINE','2026-10-10 08:02')$$);
SELECT pg_temp.expect_fail('status history going backwards', $$INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type) VALUES (1,'NEW','NEW','2026-10-10 08:10','SYSTEM')$$);
SELECT pg_temp.expect_fail('status history with wrong previous status', $$INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type,changed_by_clinician_id) VALUES (1,'IN_REVIEW','RESOLVED','2026-10-10 08:10','CLINICIAN',1)$$);
SELECT pg_temp.expect_fail('CLINICIAN actor without clinician id', $$INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type) VALUES (1,'NEW','ACKNOWLEDGED','2026-10-10 08:10','CLINICIAN')$$);
SELECT pg_temp.expect_ok('valid acknowledgement', $$INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type,changed_by_clinician_id) VALUES (1,'NEW','ACKNOWLEDGED','2026-10-10 08:10','CLINICIAN',1)$$);
SELECT pg_temp.expect_ok('alert.status synced from history', $$SELECT 1/(SELECT count(*) FROM alert WHERE alert_id=1 AND status='ACKNOWLEDGED' AND acknowledged_at IS NOT NULL)$$);
SELECT pg_temp.expect_ok('occurrence matched to a valid reading', $$UPDATE scheduled_reading_occurrence SET status='COMPLETED',matched_reading_id=1,completed_at='2026-10-10 08:00' WHERE occurrence_id=1$$);
SELECT pg_temp.expect_fail('same reading satisfies a second occurrence', $$UPDATE scheduled_reading_occurrence SET status='COMPLETED',matched_reading_id=1,completed_at='2026-10-11 08:00' WHERE occurrence_id=2$$);
SELECT pg_temp.expect_fail('occurrence matched to wrong vital type', $$UPDATE scheduled_reading_occurrence SET status='COMPLETED',matched_reading_id=4,completed_at='2026-10-11 08:00' WHERE occurrence_id=2$$);
SELECT pg_temp.expect_fail('occurrence matched to INVALID reading', $$UPDATE scheduled_reading_occurrence SET status='COMPLETED',matched_reading_id=2,completed_at='2026-10-11 08:00' WHERE occurrence_id=2$$);
SELECT pg_temp.expect_fail('MISSED occurrence without missed_at', $$UPDATE scheduled_reading_occurrence SET status='MISSED' WHERE occurrence_id=2$$);
SELECT pg_temp.expect_fail('note linked to another patient''s review', $$INSERT INTO clinical_note(patient_id,clinician_id,review_id,note_type,note_text) VALUES (2,1,1,'GENERAL','x')$$);
SELECT pg_temp.expect_fail('follow-up COMPLETED without completed_at', $$INSERT INTO follow_up(patient_id,clinician_id,followup_type,description,due_at,status) VALUES (1,1,'OTHER','x',now()+interval '1 day','COMPLETED')$$);
SELECT pg_temp.expect_fail('notification with two recipients', $$INSERT INTO notification(patient_id,recipient_patient_id,recipient_clinician_id,notification_type,title,message) VALUES (1,1,1,'UPCOMING_READING','t','m')$$);
SELECT pg_temp.expect_fail('notification with no recipient', $$INSERT INTO notification(patient_id,notification_type,title,message) VALUES (1,'UPCOMING_READING','t','m')$$);
SELECT pg_temp.expect_fail('CLINICAL_ALERT notification without alert_id', $$INSERT INTO notification(patient_id,recipient_clinician_id,notification_type,title,message) VALUES (1,1,'CLINICAL_ALERT','t','m')$$);
SELECT pg_temp.expect_fail('duplicate notification (same alert, type, recipient)', $$INSERT INTO notification(patient_id,recipient_clinician_id,notification_type,title,message,alert_id) VALUES (1,1,'CLINICAL_ALERT','t','again',1)$$);
SELECT pg_temp.expect_fail('notification source belongs to another patient', $$INSERT INTO notification(patient_id,recipient_patient_id,notification_type,title,message,alert_id) VALUES (2,2,'CLINICAL_ALERT','t','m',1)$$);
SELECT pg_temp.expect_ok('routine notification without a source', $$INSERT INTO notification(patient_id,recipient_patient_id,notification_type,title,message) VALUES (2,2,'UPCOMING_READING','t','m')$$);

-- ===== 2. access control (roles + row-level security) =====
SELECT pg_temp.as_role('patient 1 sees only own alerts', 'vitanex_patient', 1, NULL, 'SELECT count(*) FROM alert', '1');
SELECT pg_temp.as_role('patient 1 cannot see patient 3 alert', 'vitanex_patient', 1, NULL, 'SELECT count(*) FROM alert WHERE patient_id=3', '0');
SELECT pg_temp.as_role('patient cannot read internal alert columns', 'vitanex_patient', 1, NULL, 'SELECT count(primary_rule_id) FROM alert', 'ERR');
SELECT pg_temp.as_role('patient cannot read alert_evidence', 'vitanex_patient', 1, NULL, 'SELECT count(*) FROM alert_evidence', 'ERR');
SELECT pg_temp.as_role('patient cannot read clinical notes', 'vitanex_patient', 1, NULL, 'SELECT count(*) FROM clinical_note', 'ERR');
SELECT pg_temp.as_role('patient cannot read clinical reviews', 'vitanex_patient', 1, NULL, 'SELECT count(*) FROM clinical_review', 'ERR');
SELECT pg_temp.as_role('patient cannot read alert rules', 'vitanex_patient', 1, NULL, 'SELECT count(*) FROM alert_rule', 'ERR');
SELECT pg_temp.as_role('patient sees own follow-up', 'vitanex_patient', 1, NULL, 'SELECT count(*) FROM follow_up', '1');
SELECT pg_temp.as_role('patient sees only notifications addressed to them', 'vitanex_patient', 1, NULL, 'SELECT count(*) FROM notification', '1');
SELECT pg_temp.as_role('patient cannot write alert history', 'vitanex_patient', 1, NULL, $$WITH x AS (INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type) VALUES (1,'ACKNOWLEDGED','RESOLVED',now(),'SYSTEM') RETURNING 1) SELECT count(*) FROM x$$, 'ERR');
SELECT pg_temp.as_role('patient cannot edit notification text', 'vitanex_patient', 1, NULL, $$WITH x AS (UPDATE notification SET message='hacked' WHERE recipient_patient_id=1 RETURNING 1) SELECT count(*) FROM x$$, 'ERR');
SELECT pg_temp.as_role('patient can mark own notification read', 'vitanex_patient', 1, NULL, $$WITH x AS (UPDATE notification SET status='READ',read_at=now() WHERE recipient_patient_id=1 RETURNING 1) SELECT count(*) FROM x$$, '1');
SELECT pg_temp.as_role('patient cannot update another patient notification', 'vitanex_patient', 2, NULL, $$WITH x AS (UPDATE notification SET status='READ',read_at=now() WHERE recipient_patient_id=1 RETURNING 1) SELECT count(*) FROM x$$, '0');
SELECT pg_temp.as_role('no identity sees no alerts', 'vitanex_patient', NULL, NULL, 'SELECT count(*) FROM alert', '0');
SELECT pg_temp.as_role('clinician 1 sees only assigned alerts', 'vitanex_clinician', NULL, 1, 'SELECT count(*) FROM alert', '1');
SELECT pg_temp.as_role('clinician 1 sees evidence for assigned patient', 'vitanex_clinician', NULL, 1, 'SELECT count(*) FROM alert_evidence', '1');
SELECT pg_temp.as_role('clinician 1 sees rules of assigned patients only', 'vitanex_clinician', NULL, 1, 'SELECT count(*) FROM alert_rule', '3');
SELECT pg_temp.as_role('clinician 2 sees none of clinician 1 patients', 'vitanex_clinician', NULL, 2, $$SELECT count(*) FROM alert WHERE patient_id=1$$, '0');
SELECT pg_temp.as_role('clinician sees notifications addressed to them', 'vitanex_clinician', NULL, 1, 'SELECT count(*) FROM notification', '1');
SELECT pg_temp.as_role('clinician writes history for assigned alert', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type,changed_by_clinician_id) VALUES (1,'IN_REVIEW','RESOLVED','2026-10-10 09:30','CLINICIAN',1) RETURNING 1) SELECT count(*) FROM x$$, 'ERR');  -- previous_status wrong on purpose
SELECT pg_temp.as_role('clinician acknowledges-> in review (assigned alert)', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type,changed_by_clinician_id) VALUES (1,'ACKNOWLEDGED','IN_REVIEW','2026-10-10 09:00','CLINICIAN',1) RETURNING 1) SELECT count(*) FROM x$$, '1');
SELECT pg_temp.as_role('clinician cannot change history of unassigned alert', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type,changed_by_clinician_id) VALUES (2,'NEW','ACKNOWLEDGED','2026-10-10 09:00','CLINICIAN',1) RETURNING 1) SELECT count(*) FROM x$$, 'ERR');
SELECT pg_temp.as_role('clinician cannot impersonate another clinician', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type,changed_by_clinician_id) VALUES (1,'IN_REVIEW','RESOLVED','2026-10-10 09:10','CLINICIAN',2) RETURNING 1) SELECT count(*) FROM x$$, 'ERR');
SELECT pg_temp.as_role('clinician cannot update alert directly', 'vitanex_clinician', NULL, 1, $$WITH x AS (UPDATE alert SET status='RESOLVED' RETURNING 1) SELECT count(*) FROM x$$, 'ERR');
SELECT pg_temp.as_role('clinician reviews an assigned alert', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO clinical_review(alert_id,clinician_id,reviewed_at,review_outcome) VALUES (1,1,now(),'CONTINUE_MONITORING') RETURNING 1) SELECT count(*) FROM x$$, '1');
SELECT pg_temp.as_role('clinician cannot review an unassigned alert', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO clinical_review(alert_id,clinician_id,reviewed_at,review_outcome) VALUES (2,1,now(),'CONTINUE_MONITORING') RETURNING 1) SELECT count(*) FROM x$$, 'ERR');
SELECT pg_temp.as_role('clinician writes note for assigned patient', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO clinical_note(patient_id,clinician_id,note_type,note_text) VALUES (1,1,'GENERAL','ok') RETURNING 1) SELECT count(*) FROM x$$, '1');
SELECT pg_temp.as_role('clinician cannot write note for unassigned patient', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO clinical_note(patient_id,clinician_id,note_type,note_text) VALUES (3,1,'GENERAL','no') RETURNING 1) SELECT count(*) FROM x$$, 'ERR');
SELECT pg_temp.as_role('clinician creates follow-up for assigned patient', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO follow_up(patient_id,clinician_id,followup_type,description,due_at) VALUES (1,1,'PATIENT_CALL','call',now()+interval '1 day') RETURNING 1) SELECT count(*) FROM x$$, '1');
SELECT pg_temp.as_role('clinician cannot create alert rule for unassigned patient', 'vitanex_clinician', NULL, 1, $$WITH x AS (INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,low_limit,severity) VALUES (3,3,'THRESHOLD',90,'LOW') RETURNING 1) SELECT count(*) FROM x$$, 'ERR');
SELECT pg_temp.as_role('clinician cannot touch another clinician notifications', 'vitanex_clinician', NULL, 1, $$WITH x AS (UPDATE notification SET status='READ',read_at=now() WHERE recipient_clinician_id=2 RETURNING 1) SELECT count(*) FROM x$$, '0');

SELECT n, name, outcome FROM results ORDER BY n;
SELECT count(*) FILTER (WHERE outcome LIKE 'PASS%') AS passed, count(*) FILTER (WHERE outcome LIKE 'FAIL%') AS failed FROM results;
