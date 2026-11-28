-- VitaNex | COMPLETE PHASE 2 INTEGRATION VERIFICATION (Members 1, 2, 3)
-- Based on VitaNex(2).zip, 2026-11-06. PostgreSQL 14+.
-- Prerequisite: ALL 11 schema/index/trigger/security files have run successfully,
-- including nine vital_type seed rows. Run as postgres (or a test DB owner).
-- IMPORTANT: use a separate, freshly initialized vitanex_test database.
-- This script begins a transaction and ALWAYS rolls back on a successful run.
-- With ON_ERROR_STOP=1, any failing test aborts execution; the connection rolls
-- back the uncommitted test data automatically.
\set ON_ERROR_STOP on
\set VERBOSITY terse
BEGIN;
SET LOCAL search_path TO public, pg_temp;
CREATE TEMP TABLE phase2_test_results (
  test_no INT GENERATED ALWAYS AS IDENTITY, section TEXT NOT NULL,
  test_name TEXT NOT NULL, status TEXT NOT NULL, detail TEXT
) ON COMMIT DROP;

CREATE OR REPLACE FUNCTION pg_temp.expect_boolean(section_name TEXT, case_name TEXT, expression_sql TEXT)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE actual boolean;
BEGIN
  BEGIN
    EXECUTE 'SELECT (' || expression_sql || ')::boolean' INTO actual;
    INSERT INTO phase2_test_results(section,test_name,status,detail)
    VALUES(section_name,case_name,CASE WHEN actual IS TRUE THEN 'PASS' ELSE 'FAIL' END,
           'condition evaluated to '||COALESCE(actual::text,'NULL'));
  EXCEPTION WHEN OTHERS THEN
    INSERT INTO phase2_test_results(section,test_name,status,detail)
    VALUES(section_name,case_name,'FAIL',SQLSTATE||': '||left(SQLERRM,180));
  END;
END $$;

-- For EXPECT_REJECT, any exception counts as a rejection. The SQL includes
-- SET CONSTRAINTS ALL IMMEDIATE to fire deferred constraint triggers NOW.
-- The exception handler is a PL/pgSQL subtransaction: partial writes roll back.
CREATE OR REPLACE FUNCTION pg_temp.expect_sql(section_name TEXT, case_name TEXT,
  statement_sql TEXT, expect_reject boolean)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE error_text text;
BEGIN
  BEGIN
    EXECUTE statement_sql;
    SET CONSTRAINTS ALL IMMEDIATE;
    SET CONSTRAINTS ALL DEFERRED;
    INSERT INTO phase2_test_results(section,test_name,status,detail)
    VALUES(section_name,case_name,CASE WHEN expect_reject THEN 'FAIL' ELSE 'PASS' END,
           CASE WHEN expect_reject THEN 'Invalid operation was accepted' ELSE 'Accepted' END);
  EXCEPTION WHEN OTHERS THEN
    error_text := SQLSTATE||': '||left(SQLERRM,180);
    -- Exception undoes all changes in this inner block, including SET CONSTRAINTS.
    INSERT INTO phase2_test_results(section,test_name,status,detail)
    VALUES(section_name,case_name,CASE WHEN expect_reject THEN 'PASS' ELSE 'FAIL' END,error_text);
  END;
END $$;

-- Insist on an otherwise EMPTY TEST database. Never run on working data.
DO $$ BEGIN
 IF (SELECT count(*) FROM clinician)<>0 OR (SELECT count(*) FROM patient)<>0
 OR (SELECT count(*) FROM vital_reading)<>0 OR (SELECT count(*) FROM alert)<>0 THEN
   RAISE EXCEPTION 'STOP: Test DB already contains VitaNex sample/production data';
 END IF;
END $$;

-- ===== A. Schema and fixed catalog =====

SELECT pg_temp.expect_boolean('SCHEMA','All 22 required tables', $$SELECT (SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename = ANY (ARRAY['clinician','patient','device','device_status_history','monitoring_plan','monitoring_schedule','user_account','vital_type','vital_reading','blood_pressure_detail','step_aggregate','sleep_session','reading_context','scheduled_reading_occurrence','alert_rule','alert','alert_evidence','alert_status_history','clinical_review','clinical_note','follow_up','notification'])) = 22$$);

SELECT pg_temp.expect_boolean('SCHEMA','Nine vital types seeded', $sql$SELECT count(*)=9 AND min(vital_type_id)=1 AND max(vital_type_id)=9 FROM vital_type$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','Device has composite (device_id,patient_id) key', $sql$SELECT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='device'::regclass AND contype='u' AND pg_get_constraintdef(oid) LIKE '%(device_id, patient_id)%')$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','All 22 tables have primary keys', $sql$SELECT count(DISTINCT conrelid)=22 FROM pg_constraint WHERE contype='p' AND conrelid IN (SELECT oid FROM pg_class WHERE relname = ANY (ARRAY['clinician','patient','device','device_status_history','monitoring_plan','monitoring_schedule','user_account','vital_type','vital_reading','blood_pressure_detail','step_aggregate','sleep_session','reading_context','scheduled_reading_occurrence','alert_rule','alert','alert_evidence','alert_status_history','clinical_review','clinical_note','follow_up','notification']) AND relnamespace='public'::regnamespace)$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','Vital reading device-event unique index', $sql$SELECT to_regclass('public.ux_vital_reading_device_event') IS NOT NULL$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','One active monitoring plan index', $sql$SELECT to_regclass('public.ux_one_active_monitoring_plan') IS NOT NULL$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','Clinical alert uniqueness index', $sql$SELECT to_regclass('public.ux_alert_open_episode') IS NOT NULL$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','Patient role exists', $sql$SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='vitanex_patient')$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','Clinician role exists', $sql$SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='vitanex_clinician')$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','Service role exists', $sql$SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='vitanex_service')$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','RLS enabled on patient', $sql$SELECT relrowsecurity FROM pg_class WHERE oid='patient'::regclass$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','RLS enabled on alert', $sql$SELECT relrowsecurity FROM pg_class WHERE oid='alert'::regclass$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','RLS enabled on notification', $sql$SELECT relrowsecurity FROM pg_class WHERE oid='notification'::regclass$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','Alert initial-history trigger', $sql$SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid='alert'::regclass AND tgname='trg_alert_initial_history' AND NOT tgisinternal)$sql$);

SELECT pg_temp.expect_boolean('SCHEMA','Reading detail trigger', $sql$SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid='vital_reading'::regclass AND tgname='ct_blood_pressure_reading' AND NOT tgisinternal)$sql$);

-- ===== B. Seed fixtures for integration tests =====
-- Fixtures are rolled back at end. Do not rely on any fixed identity values.
INSERT INTO clinician(first_name,last_name,email)
VALUES('Test','Clinician A','phase2-c1@example.test'),('Test','Clinician B','phase2-c2@example.test');
INSERT INTO patient(clinician_id,first_name,last_name,date_of_birth,email)
SELECT clinician_id,'Sample','Patient 1','1985-06-12','phase2-p1@example.test'
FROM clinician WHERE email='phase2-c1@example.test';
INSERT INTO patient(clinician_id,first_name,last_name,date_of_birth,email)
SELECT clinician_id,'Sample','Patient 2','1990-06-12','phase2-p2@example.test'
FROM clinician WHERE email='phase2-c2@example.test';
INSERT INTO device(patient_id,device_type,device_name,device_identifier)
SELECT patient_id,'SMARTWATCH','Test Wearable','phase2-device-1'
FROM patient WHERE email='phase2-p1@example.test';
INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date)
SELECT patient_id,clinician_id,'Phase2 test plan','2026-10-01'
FROM patient WHERE email='phase2-p1@example.test';
INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date)
SELECT patient_id,clinician_id,'Phase2 test plan','2026-10-01'
FROM patient WHERE email='phase2-p2@example.test';
INSERT INTO monitoring_schedule(plan_id,vital_type_id,frequency_type,scheduled_time,expected_source)
SELECT plan_id,3,'DAILY','09:00','MANUAL' FROM monitoring_plan
WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test');
INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status)
SELECT patient_id,3,96,'2026-10-10 09:00+00','2026-10-10 09:02+00','MANUAL','VALID'
FROM patient WHERE email='phase2-p1@example.test';
INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status)
SELECT patient_id,3,0,'2026-10-11 09:00+00','2026-10-11 09:02+00','MANUAL','INVALID'
FROM patient WHERE email='phase2-p1@example.test';
INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status)
SELECT patient_id,3,97,'2026-10-10 09:00+00','2026-10-10 09:02+00','MANUAL','VALID'
FROM patient WHERE email='phase2-p2@example.test';
INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at)
SELECT schedule_id,'2026-10-10 09:00+00','2026-10-10 09:30+00'
FROM monitoring_schedule WHERE vital_type_id=3;
INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,low_limit,severity,escalation_delay_minutes)
SELECT plan_id,3,'THRESHOLD',94,'HIGH',30 FROM monitoring_plan;
INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at)
SELECT p.patient_id,3,ar.rule_id,p.clinician_id,'HIGH','2026-10-10 09:01+00','2026-10-10 09:01+00'
FROM patient p JOIN monitoring_plan mp ON mp.patient_id=p.patient_id
JOIN alert_rule ar ON ar.plan_id=mp.plan_id
WHERE p.email='phase2-p1@example.test';

-- ===== C. Member 1: patient / device / plan / account =====

SELECT pg_temp.expect_sql('MEMBER1','Reject patient with nonexistent clinician', $case$INSERT INTO patient(clinician_id,first_name,last_name,date_of_birth,email) VALUES(-123,'X','Y','1980-01-01','bad-patient@example.test')$case$, true);

SELECT pg_temp.expect_sql('MEMBER1','Reject invalid device battery', $case$INSERT INTO device(patient_id,device_type,device_name,device_identifier,battery_level) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),'SMARTWATCH','Bad','bad-battery',101)$case$, true);

SELECT pg_temp.expect_sql('MEMBER1','Reject device event received before occurred', $case$INSERT INTO device_status_history(device_id,event_type,occurred_at,received_at) VALUES((SELECT device_id FROM device WHERE device_identifier='phase2-device-1'),'CONNECTED','2026-10-11','2026-10-10')$case$, true);

SELECT pg_temp.expect_sql('MEMBER1','Accept connectivity device event', $case$INSERT INTO device_status_history(device_id,event_type,occurred_at,received_at) VALUES((SELECT device_id FROM device WHERE device_identifier='phase2-device-1'),'CONNECTED','2026-10-10','2026-10-10')$case$, false);

SELECT pg_temp.expect_sql('MEMBER1','Reject second active plan for same patient', $case$INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),(SELECT clinician_id FROM clinician WHERE email='phase2-c1@example.test'),'Second active','2026-10-02')$case$, true);

SELECT pg_temp.expect_sql('MEMBER1','Reject plan clinician different from patient', $case$INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date,status) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),(SELECT clinician_id FROM clinician WHERE email='phase2-c2@example.test'),'Wrong clinician','2026-10-02','COMPLETED')$case$, true);

SELECT pg_temp.expect_sql('MEMBER1','Reject device schedule for wrong patient', $case$INSERT INTO monitoring_schedule(plan_id,vital_type_id,frequency_type,scheduled_time,expected_source,device_id) VALUES((SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p2@example.test')),2,'DAILY','07:00','DEVICE',(SELECT device_id FROM device WHERE device_identifier='phase2-device-1'))$case$, true);

SELECT pg_temp.expect_sql('MEMBER1','Reject user_account with mismatched role', $case$INSERT INTO user_account(email,password_hash,role,patient_id) VALUES('badaccount@example.test',repeat('x',30),'CLINICIAN',(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'))$case$, true);

SELECT pg_temp.expect_sql('MEMBER1','Accept patient-linked user_account', $case$INSERT INTO user_account(email,password_hash,role,patient_id) VALUES('phase2-p1@example.test',repeat('x',30),'PATIENT',(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'))$case$, false);

SELECT pg_temp.expect_boolean('MEMBER1','Device latest status updated', $sql$SELECT current_status='CONNECTED' FROM device WHERE device_id=(SELECT device_id FROM device WHERE device_identifier='phase2-device-1')$sql$);

-- ===== D. Member 2: readings / detail / context =====

SELECT pg_temp.expect_sql('MEMBER2','Reject reading device owned by another patient', $case$INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,device_id,recorded_at,received_at,source) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p2@example.test'),2,78,(SELECT device_id FROM device WHERE device_identifier='phase2-device-1'),'2026-10-10','2026-10-10','DEVICE')$case$, true);

SELECT pg_temp.expect_sql('MEMBER2','Reject reading received before recorded', $case$INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),2,78,'2026-10-11','2026-10-10','MANUAL')$case$, true);

SELECT pg_temp.expect_sql('MEMBER2','Reject SpO2 above 100 marked VALID', $case$INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),3,105,'2026-10-10','2026-10-10','MANUAL')$case$, true);

SELECT pg_temp.expect_sql('MEMBER2','Reject scalar reading with null value', $case$INSERT INTO vital_reading(patient_id,vital_type_id,recorded_at,received_at,source) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),2,'2026-10-10','2026-10-10','MANUAL')$case$, true);

SELECT pg_temp.expect_sql('MEMBER2','Reject BP VALID without required BP detail (deferred)', $case$INSERT INTO vital_reading(patient_id,vital_type_id,recorded_at,received_at,source) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),1,'2026-10-10','2026-10-10','MANUAL')$case$, true);

SELECT pg_temp.expect_sql('MEMBER2','Reject steps VALID without step_aggregate (deferred)', $case$INSERT INTO vital_reading(patient_id,vital_type_id,device_id,recorded_at,received_at,source) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),8,(SELECT device_id FROM device WHERE device_identifier='phase2-device-1'),'2026-10-10','2026-10-10','DEVICE')$case$, true);

SELECT pg_temp.expect_sql('MEMBER2','Reject sleep VALID without sleep_session (deferred)', $case$INSERT INTO vital_reading(patient_id,vital_type_id,device_id,recorded_at,received_at,source) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),9,(SELECT device_id FROM device WHERE device_identifier='phase2-device-1'),'2026-10-10','2026-10-10','DEVICE')$case$, true);

SELECT pg_temp.expect_sql('MEMBER2','Reject invalid reading context for SpO2', $case$INSERT INTO reading_context(reading_id,context_type,context_value) VALUES((SELECT reading_id FROM vital_reading WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test') AND vital_type_id=3 AND numeric_value=96),'POSTURE','SEATED')$case$, true);

SELECT pg_temp.expect_sql('MEMBER2','Accept flagged invalid SpO2 reading already present', $case$SELECT 1 FROM vital_reading WHERE reading_id=(SELECT reading_id FROM vital_reading WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test') AND vital_type_id=3 AND numeric_value=0) AND quality_status='INVALID'$case$, false);

SELECT pg_temp.expect_sql('MEMBER2','Reject duplicate device event', $case$INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,device_id,recorded_at,received_at,source,external_event_id) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),2,70,(SELECT device_id FROM device WHERE device_identifier='phase2-device-1'),'2026-10-10','2026-10-10','DEVICE','duplicated-event') , ((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),2,71,(SELECT device_id FROM device WHERE device_identifier='phase2-device-1'),'2026-10-10','2026-10-10','DEVICE','duplicated-event')$case$, true);

-- ===== E. Clinical workflows: alerts / occurrences / clinical care / notifications =====

SELECT pg_temp.expect_boolean('CLINICAL','Initial NEW alert history created', $sql$SELECT count(*)=1 FROM alert_status_history WHERE alert_id=(SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')) AND previous_status IS NULL AND new_status='NEW'$sql$);

SELECT pg_temp.expect_sql('CLINICAL','Reject clinical alert rule for wellness steps', $case$INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,high_limit,severity) VALUES((SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')),8,'THRESHOLD',1000,'LOW')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Reject duplicate open alert', $case$INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),3,(SELECT rule_id FROM alert_rule WHERE plan_id=(SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')) AND vital_type_id=3),(SELECT clinician_id FROM clinician WHERE email='phase2-c1@example.test'),'HIGH','2026-10-10','2026-10-10')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Reject alert with wrong clinician', $case$INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p2@example.test'),3,(SELECT rule_id FROM alert_rule WHERE plan_id=(SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p2@example.test')) AND vital_type_id=3),(SELECT clinician_id FROM clinician WHERE email='phase2-c1@example.test'),'HIGH','2026-10-10','2026-10-10')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Reject evidence referencing INVALID reading', $case$INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at) VALUES((SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')),(SELECT reading_id FROM vital_reading WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test') AND vital_type_id=3 AND numeric_value=0),(SELECT rule_id FROM alert_rule WHERE plan_id=(SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')) AND vital_type_id=3),'THRESHOLD',0,'2026-10-10')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Reject evidence referencing another patient', $case$INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at) VALUES((SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')),(SELECT reading_id FROM vital_reading WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p2@example.test') AND vital_type_id=3),(SELECT rule_id FROM alert_rule WHERE plan_id=(SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')) AND vital_type_id=3),'THRESHOLD',97,'2026-10-10')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Accept valid evidence', $case$INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at) VALUES((SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')),(SELECT reading_id FROM vital_reading WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test') AND vital_type_id=3 AND numeric_value=96),(SELECT rule_id FROM alert_rule WHERE plan_id=(SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')) AND vital_type_id=3),'THRESHOLD',96,'2026-10-10')$case$, false);

SELECT pg_temp.expect_sql('CLINICAL','Reject occurrence matched to INVALID reading', $case$UPDATE scheduled_reading_occurrence SET status='COMPLETED',matched_reading_id=(SELECT reading_id FROM vital_reading WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test') AND vital_type_id=3 AND numeric_value=0),completed_at='2026-10-10' WHERE occurrence_id=(SELECT occurrence_id FROM scheduled_reading_occurrence WHERE schedule_id=(SELECT schedule_id FROM monitoring_schedule WHERE plan_id=(SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')) AND vital_type_id=3))$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Accept occurrence matched to VALID reading', $case$UPDATE scheduled_reading_occurrence SET status='COMPLETED',matched_reading_id=(SELECT reading_id FROM vital_reading WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test') AND vital_type_id=3 AND numeric_value=96),completed_at='2026-10-10' WHERE occurrence_id=(SELECT occurrence_id FROM scheduled_reading_occurrence WHERE schedule_id=(SELECT schedule_id FROM monitoring_schedule WHERE plan_id=(SELECT plan_id FROM monitoring_plan WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')) AND vital_type_id=3))$case$, false);

SELECT pg_temp.expect_sql('CLINICAL','Reject forward transition with wrong previous state', $case$INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type) VALUES((SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')),'IN_REVIEW','RESOLVED','2026-10-10 10:00+00','SYSTEM')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Accept NEW -> ACKNOWLEDGED', $case$INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type,changed_by_clinician_id) VALUES((SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')),'NEW','ACKNOWLEDGED','2026-10-10 10:00+00','CLINICIAN',(SELECT clinician_id FROM clinician WHERE email='phase2-c1@example.test'))$case$, false);

SELECT pg_temp.expect_boolean('CLINICAL','Alert status synced from history', $sql$SELECT status='ACKNOWLEDGED' AND acknowledged_at IS NOT NULL FROM alert WHERE alert_id=(SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'))$sql$);

SELECT pg_temp.expect_sql('CLINICAL','Accept valid clinical review', $case$INSERT INTO clinical_review(alert_id,clinician_id,reviewed_at,review_outcome) VALUES((SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')),(SELECT clinician_id FROM clinician WHERE email='phase2-c1@example.test'),'2026-10-10','CONTINUE_MONITORING')$case$, false);

SELECT pg_temp.expect_sql('CLINICAL','Reject note linked to wrong patient', $case$INSERT INTO clinical_note(patient_id,clinician_id,review_id,note_type,note_text) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p2@example.test'),(SELECT clinician_id FROM clinician WHERE email='phase2-c1@example.test'),(SELECT review_id FROM clinical_review WHERE alert_id=(SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')) LIMIT 1),'GENERAL','Invalid patient')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Reject follow-up completed without timestamp', $case$INSERT INTO follow_up(patient_id,clinician_id,followup_type,description,due_at,status) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),(SELECT clinician_id FROM clinician WHERE email='phase2-c1@example.test'),'PATIENT_CALL','Phone','2100-01-01','COMPLETED')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Reject notification with two recipients', $case$INSERT INTO notification(patient_id,recipient_patient_id,recipient_clinician_id,notification_type,title,message) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),(SELECT clinician_id FROM clinician WHERE email='phase2-c1@example.test'),'UPCOMING_READING','Test','Test')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Reject clinical alert notification without alert source', $case$INSERT INTO notification(patient_id,recipient_patient_id,notification_type,title,message) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),'CLINICAL_ALERT','Test','Test')$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Reject notification source for another patient', $case$INSERT INTO notification(patient_id,recipient_patient_id,notification_type,title,message,alert_id) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p2@example.test'),(SELECT patient_id FROM patient WHERE email='phase2-p2@example.test'),'CLINICAL_ALERT','Test','Test',(SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')))$case$, true);

SELECT pg_temp.expect_sql('CLINICAL','Accept valid clinical notification', $case$INSERT INTO notification(patient_id,recipient_patient_id,notification_type,title,message,alert_id) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),'CLINICAL_ALERT','Test','Test',(SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')))$case$, false);

SELECT pg_temp.expect_sql('CLINICAL','Reject duplicate notification for same alert and recipient', $case$INSERT INTO notification(patient_id,recipient_patient_id,notification_type,title,message,alert_id) VALUES((SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test'),'CLINICAL_ALERT','Test Again','Test Again',(SELECT alert_id FROM alert WHERE patient_id=(SELECT patient_id FROM patient WHERE email='phase2-p1@example.test')))$case$, true);

-- ===== F. Basic runtime RLS checks (scope and protected columns) =====
-- SET LOCAL ROLE is used only inside a temporary verifier function.
-- Must be run by postgres or a login allowed to SET ROLE to both app roles.
CREATE OR REPLACE FUNCTION pg_temp.test_identity(kind text, address text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE outval text;
BEGIN
 IF kind='PATIENT' THEN SELECT patient_id::text INTO outval FROM patient WHERE email=address;
 ELSE SELECT clinician_id::text INTO outval FROM clinician WHERE email=address; END IF;
 RETURN outval;
END $$;
CREATE OR REPLACE FUNCTION pg_temp.expect_rls(
 case_name text, role_name text, patient_email text, clinician_email text,
 query_text text, expected text)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE result text; err text;
BEGIN
 BEGIN
  PERFORM set_config('app.patient_id',COALESCE(pg_temp.test_identity('PATIENT',patient_email),''),true);
  PERFORM set_config('app.clinician_id',COALESCE(pg_temp.test_identity('CLINICIAN',clinician_email),''),true);
  EXECUTE format('SET LOCAL ROLE %I',role_name);
  EXECUTE query_text INTO result;
  RESET ROLE;
  INSERT INTO phase2_test_results(section,test_name,status,detail)
  VALUES('RLS',case_name,CASE WHEN expected<>'ERROR' AND result IS NOT DISTINCT FROM expected THEN 'PASS' ELSE 'FAIL' END,
         'got '||COALESCE(result,'NULL')||', expected '||expected);
 EXCEPTION WHEN OTHERS THEN
  err:=SQLSTATE||': '||left(SQLERRM,150);
  RESET ROLE;
  INSERT INTO phase2_test_results(section,test_name,status,detail)
  VALUES('RLS',case_name,CASE WHEN expected='ERROR' THEN 'PASS' ELSE 'FAIL' END,err);
 END;
END $$;
SELECT pg_temp.expect_rls('Patient sees own profile only','vitanex_patient','phase2-p1@example.test',NULL,
 'SELECT count(*)::text FROM patient','1');
SELECT pg_temp.expect_rls('Patient sees own alert only','vitanex_patient','phase2-p1@example.test',NULL,
 'SELECT count(*)::text FROM alert','1');
SELECT pg_temp.expect_rls('Patient cannot see internal alert rule','vitanex_patient','phase2-p1@example.test',NULL,
 'SELECT count(*)::text FROM alert_rule','ERROR');
SELECT pg_temp.expect_rls('Patient sees own notification','vitanex_patient','phase2-p1@example.test',NULL,
 'SELECT count(*)::text FROM notification','1');
SELECT pg_temp.expect_rls('Other patient does not see P1 alert','vitanex_patient','phase2-p2@example.test',NULL,
 'SELECT count(*)::text FROM alert','0');
SELECT pg_temp.expect_rls('Assigned clinician sees P1 alert','vitanex_clinician',NULL,'phase2-c1@example.test',
 'SELECT count(*)::text FROM alert','1');
SELECT pg_temp.expect_rls('Unassigned clinician cannot see P1 alert','vitanex_clinician',NULL,'phase2-c2@example.test',
 'SELECT count(*)::text FROM alert','0');

-- ===== G. Summary and mandatory PASS/FAIL gate =====
SELECT section, count(*) FILTER (WHERE status='PASS') AS passed,
       count(*) FILTER (WHERE status='FAIL') AS failed
FROM phase2_test_results GROUP BY section ORDER BY section;
SELECT test_no, section, test_name, status, detail
FROM phase2_test_results ORDER BY test_no;
DO $$ DECLARE failed int; total int; BEGIN
 SELECT count(*) FILTER (WHERE status='FAIL'),count(*) INTO failed,total FROM phase2_test_results;
 IF failed > 0 THEN
   RAISE EXCEPTION 'PHASE 2 FAILED: % of % checks failed. Review FAIL rows above. Test transaction will be rolled back.',failed,total;
 END IF;
 RAISE NOTICE 'PHASE 2 PASS: all % checks passed. Rolling back all fixture rows.',total;
END $$;
ROLLBACK;
