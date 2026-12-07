-- VitaNex clinical integrity triggers and supporting functions.
-- Requires clinical tables and the vitanex_is_valid_context() helper.
-- All functions are SECURITY DEFINER so integrity checks behave the same for every database role.
BEGIN;

-- Alert rule context pair must be valid for the vital type.
CREATE OR REPLACE FUNCTION vitanex_check_alert_rule_context() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
 IF NEW.context_type IS NOT NULL AND vitanex_is_valid_context(NEW.vital_type_id, NEW.context_type, NEW.context_value) IS NOT TRUE THEN
  RAISE EXCEPTION 'Context %=% is not valid for vital type %', NEW.context_type, NEW.context_value, NEW.vital_type_id;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER trg_alert_rule_context BEFORE INSERT OR UPDATE ON alert_rule
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_alert_rule_context();

-- A matched reading must satisfy the occurrence's monitoring requirements.
CREATE OR REPLACE FUNCTION vitanex_check_occurrence_match()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF NEW.matched_reading_id IS NOT NULL
       AND NOT EXISTS (
        SELECT 1
        FROM public.monitoring_schedule s
        JOIN public.monitoring_plan p
            ON p.plan_id = s.plan_id
        JOIN public.vital_reading r
            ON r.patient_id = p.patient_id
           AND r.vital_type_id = s.vital_type_id
        WHERE s.schedule_id = NEW.schedule_id
          AND r.reading_id = NEW.matched_reading_id
          AND r.quality_status = 'VALID'
          AND r.recorded_at >= NEW.due_at
          AND r.recorded_at <= NEW.grace_deadline_at
          AND r.source = COALESCE(
              NEW.expected_source,
              s.expected_source
          )
          AND r.device_id IS NOT DISTINCT FROM (
              CASE
                  WHEN NEW.expected_source IS NULL
                      THEN s.device_id
                  ELSE NEW.expected_device_id
              END
          )
    ) THEN
        RAISE EXCEPTION
            'Reading % does not satisfy occurrence monitoring requirements',
            NEW.matched_reading_id;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_occurrence_match BEFORE INSERT OR UPDATE ON scheduled_reading_occurrence
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_occurrence_match();

-- Alert must match its rule (vital type, patient), start as NEW, and name the patient's current clinician
CREATE OR REPLACE FUNCTION vitanex_check_alert_consistency() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM alert_rule r JOIN monitoring_plan p ON p.plan_id=r.plan_id
                WHERE r.rule_id=NEW.primary_rule_id AND r.vital_type_id=NEW.vital_type_id AND p.patient_id=NEW.patient_id) THEN
  RAISE EXCEPTION 'Primary rule % does not match the alert patient or vital type', NEW.primary_rule_id;
 END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'NEW' THEN RAISE EXCEPTION 'An alert must be created with status NEW'; END IF;
  IF NOT EXISTS (SELECT 1 FROM patient WHERE patient_id=NEW.patient_id AND clinician_id=NEW.clinician_id) THEN
   RAISE EXCEPTION 'Alert clinician must be the patient''s assigned clinician';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER trg_alert_consistency BEFORE INSERT OR UPDATE OF patient_id,vital_type_id,primary_rule_id ON alert
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_alert_consistency();

-- Every alert gets an initial NEW history row
CREATE OR REPLACE FUNCTION vitanex_alert_initial_history() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
 INSERT INTO alert_status_history(alert_id,previous_status,new_status,changed_at,changed_by_actor_type)
 VALUES (NEW.alert_id,NULL,'NEW',NEW.triggered_at,'SYSTEM');
 RETURN NULL;
END $$;
CREATE TRIGGER trg_alert_initial_history AFTER INSERT ON alert
 FOR EACH ROW EXECUTE FUNCTION vitanex_alert_initial_history();

-- Lifecycle NEW -> ACKNOWLEDGED -> IN_REVIEW -> RESOLVED, forward only
CREATE OR REPLACE FUNCTION vitanex_status_rank(s TEXT) RETURNS INT LANGUAGE sql IMMUTABLE AS $$
 SELECT CASE s WHEN 'NEW' THEN 1 WHEN 'ACKNOWLEDGED' THEN 2 WHEN 'IN_REVIEW' THEN 3 WHEN 'RESOLVED' THEN 4 END $$;
CREATE OR REPLACE FUNCTION vitanex_check_history_transition() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE a RECORD;
BEGIN
  SELECT status, triggered_at INTO a FROM alert WHERE alert_id=NEW.alert_id FOR UPDATE; IF NEW.new_status='NEW' THEN
  IF EXISTS (SELECT 1 FROM alert_status_history WHERE alert_id=NEW.alert_id) THEN
   RAISE EXCEPTION 'Alert % already has an initial status', NEW.alert_id; END IF;
 ELSIF NEW.previous_status IS DISTINCT FROM a.status OR vitanex_status_rank(NEW.new_status) <= vitanex_status_rank(a.status) THEN
  RAISE EXCEPTION 'Invalid alert status transition % -> % (current %)', NEW.previous_status, NEW.new_status, a.status;
 END IF;
 IF NEW.changed_at < a.triggered_at THEN RAISE EXCEPTION 'Status change cannot precede the alert trigger time'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER trg_history_transition BEFORE INSERT ON alert_status_history
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_history_transition();

-- Keep alert.status / acknowledged_at / resolved_at in sync with the history (clinicians never update alert directly)
CREATE OR REPLACE FUNCTION vitanex_sync_alert_from_history() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
 IF NEW.new_status<>'NEW' THEN
  UPDATE alert SET status=NEW.new_status,
    acknowledged_at=CASE WHEN NEW.new_status IN ('ACKNOWLEDGED','IN_REVIEW') THEN COALESCE(acknowledged_at,NEW.changed_at) ELSE acknowledged_at END,
    resolved_at=CASE WHEN NEW.new_status='RESOLVED' THEN NEW.changed_at ELSE resolved_at END
  WHERE alert_id=NEW.alert_id;
 END IF;
 RETURN NULL;
END $$;
CREATE TRIGGER trg_history_sync_alert AFTER INSERT ON alert_status_history
 FOR EACH ROW EXECUTE FUNCTION vitanex_sync_alert_from_history();

-- Evidence: same patient and vital type as the alert, VALID reading only, rule must match the alert
CREATE OR REPLACE FUNCTION vitanex_check_alert_evidence() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE a RECORD;
BEGIN
 SELECT patient_id, vital_type_id INTO a FROM alert WHERE alert_id=NEW.alert_id;
 IF NEW.reading_id IS NOT NULL AND NOT EXISTS (
   SELECT 1 FROM vital_reading WHERE reading_id=NEW.reading_id AND patient_id=a.patient_id
     AND vital_type_id=a.vital_type_id AND quality_status='VALID') THEN
  RAISE EXCEPTION 'Evidence reading % must be a VALID reading of the alert patient and vital type', NEW.reading_id;
 END IF;
 IF NOT EXISTS (SELECT 1 FROM alert_rule r JOIN monitoring_plan p ON p.plan_id=r.plan_id
                WHERE r.rule_id=NEW.rule_id AND r.vital_type_id=a.vital_type_id AND p.patient_id=a.patient_id) THEN
  RAISE EXCEPTION 'Evidence rule % does not match the alert', NEW.rule_id;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER trg_alert_evidence_check BEFORE INSERT OR UPDATE ON alert_evidence
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_alert_evidence();

-- Notes and follow-ups linked to a review must belong to that review's patient
CREATE OR REPLACE FUNCTION vitanex_check_review_patient() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
 IF NEW.review_id IS NOT NULL AND NOT EXISTS (
   SELECT 1 FROM clinical_review cr JOIN alert a ON a.alert_id=cr.alert_id
   WHERE cr.review_id=NEW.review_id AND a.patient_id=NEW.patient_id) THEN
  RAISE EXCEPTION '% links a review that belongs to a different patient', TG_TABLE_NAME;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER trg_note_review_patient BEFORE INSERT OR UPDATE ON clinical_note
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_review_patient();
CREATE TRIGGER trg_followup_review_patient BEFORE INSERT OR UPDATE ON follow_up
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_review_patient();

-- A notification's source must belong to the notification's patient
CREATE OR REPLACE FUNCTION vitanex_check_notification_source() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
 IF NEW.alert_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM alert WHERE alert_id=NEW.alert_id AND patient_id=NEW.patient_id) THEN
  RAISE EXCEPTION 'Alert % belongs to a different patient', NEW.alert_id; END IF;
 IF NEW.occurrence_id IS NOT NULL AND NOT EXISTS (
   SELECT 1 FROM scheduled_reading_occurrence o JOIN monitoring_schedule s ON s.schedule_id=o.schedule_id
   JOIN monitoring_plan p ON p.plan_id=s.plan_id WHERE o.occurrence_id=NEW.occurrence_id AND p.patient_id=NEW.patient_id) THEN
  RAISE EXCEPTION 'Occurrence % belongs to a different patient', NEW.occurrence_id; END IF;
 IF NEW.device_event_id IS NOT NULL AND NOT EXISTS (
   SELECT 1 FROM device_status_history h JOIN device d ON d.device_id=h.device_id
   WHERE h.device_event_id=NEW.device_event_id AND d.patient_id=NEW.patient_id) THEN
  RAISE EXCEPTION 'Device event % belongs to a different patient', NEW.device_event_id; END IF;
 IF NEW.followup_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM follow_up WHERE followup_id=NEW.followup_id AND patient_id=NEW.patient_id) THEN
  RAISE EXCEPTION 'Follow-up % belongs to a different patient', NEW.followup_id; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER trg_notification_source BEFORE INSERT OR UPDATE ON notification
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_notification_source();

COMMIT;
