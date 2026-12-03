-- VitaNex clinical security: grants and row-level security.
-- Requires the core security setup, which creates the roles and helper functions used here:
-- vitanex_patient_identity, vitanex_clinician_identity, vitanex_is_assigned, vitanex_can_see_patient).
-- Row scope = RLS policies. Column scope = column-level GRANTs (patients never see internal alert fields).
BEGIN;

REVOKE ALL ON scheduled_reading_occurrence, alert_rule, alert, alert_evidence, alert_status_history,
              clinical_review, clinical_note, follow_up, notification FROM PUBLIC;

-- Helpers: resolve the owning patient without re-entering RLS
CREATE OR REPLACE FUNCTION vitanex_owner_alert(key bigint) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT patient_id FROM alert WHERE alert_id=$1 $$;
CREATE OR REPLACE FUNCTION vitanex_owner_alert_rule(key bigint) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT patient_id FROM monitoring_plan WHERE plan_id=$1 $$;
CREATE OR REPLACE FUNCTION vitanex_owner_scheduled_reading_occurrence(key bigint) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$
 SELECT p.patient_id FROM monitoring_schedule s JOIN monitoring_plan p ON p.plan_id=s.plan_id WHERE s.schedule_id=$1 $$;
REVOKE ALL ON FUNCTION vitanex_owner_alert(bigint), vitanex_owner_alert_rule(bigint), vitanex_owner_scheduled_reading_occurrence(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION vitanex_owner_alert(bigint), vitanex_owner_alert_rule(bigint), vitanex_owner_scheduled_reading_occurrence(bigint)
 TO vitanex_patient, vitanex_clinician;

ALTER TABLE scheduled_reading_occurrence ENABLE ROW LEVEL SECURITY;
ALTER TABLE alert_rule ENABLE ROW LEVEL SECURITY;
ALTER TABLE alert ENABLE ROW LEVEL SECURITY;
ALTER TABLE alert_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE alert_status_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE clinical_review ENABLE ROW LEVEL SECURITY;
ALTER TABLE clinical_note ENABLE ROW LEVEL SECURITY;
ALTER TABLE follow_up ENABLE ROW LEVEL SECURITY;
ALTER TABLE notification ENABLE ROW LEVEL SECURITY;

-- ---- Row scope (SELECT) ----
-- Patient + clinician: own / assigned rows
CREATE POLICY sel_scheduled_reading_occurrence ON scheduled_reading_occurrence FOR SELECT TO vitanex_patient,vitanex_clinician
 USING (vitanex_can_see_patient(vitanex_owner_scheduled_reading_occurrence(schedule_id)));
CREATE POLICY sel_alert ON alert FOR SELECT TO vitanex_patient,vitanex_clinician USING (vitanex_can_see_patient(patient_id));
CREATE POLICY sel_alert_status_history ON alert_status_history FOR SELECT TO vitanex_patient,vitanex_clinician
 USING (vitanex_can_see_patient(vitanex_owner_alert(alert_id)));
CREATE POLICY sel_follow_up ON follow_up FOR SELECT TO vitanex_patient,vitanex_clinician USING (vitanex_can_see_patient(patient_id));
-- Clinician only (patients have no access to internal rules, evidence, reviews or notes)
CREATE POLICY sel_alert_rule ON alert_rule FOR SELECT TO vitanex_clinician USING (vitanex_is_assigned(vitanex_owner_alert_rule(plan_id)));
CREATE POLICY sel_alert_evidence ON alert_evidence FOR SELECT TO vitanex_clinician USING (vitanex_is_assigned(vitanex_owner_alert(alert_id)));
CREATE POLICY sel_clinical_review ON clinical_review FOR SELECT TO vitanex_clinician USING (vitanex_is_assigned(vitanex_owner_alert(alert_id)));
CREATE POLICY sel_clinical_note ON clinical_note FOR SELECT TO vitanex_clinician USING (vitanex_is_assigned(patient_id));
-- Notifications: by RECIPIENT, not by associated patient
CREATE POLICY sel_notification_patient ON notification FOR SELECT TO vitanex_patient
 USING (recipient_patient_id IS NOT NULL AND recipient_patient_id = vitanex_patient_identity());
CREATE POLICY sel_notification_clinician ON notification FOR SELECT TO vitanex_clinician
 USING (recipient_clinician_id IS NOT NULL AND recipient_clinician_id = vitanex_clinician_identity());

-- ---- Column scope (what each role may read) ----
GRANT SELECT ON scheduled_reading_occurrence, alert, alert_status_history, follow_up TO vitanex_clinician;
GRANT SELECT ON alert_rule, alert_evidence, clinical_review, clinical_note TO vitanex_clinician;
-- Patient-facing subsets only (no rule ids, clinician ids, review links, reasons)
GRANT SELECT (occurrence_id, schedule_id, due_at, grace_deadline_at, status, completed_at, missed_at) ON scheduled_reading_occurrence TO vitanex_patient;
GRANT SELECT (alert_id, patient_id, vital_type_id, severity, status, triggered_at, last_triggered_at, acknowledged_at, resolved_at) ON alert TO vitanex_patient;
GRANT SELECT (history_id, alert_id, previous_status, new_status, changed_at, changed_by_actor_type) ON alert_status_history TO vitanex_patient;
GRANT SELECT (followup_id, patient_id, followup_type, description, assigned_at, due_at, status, completed_at) ON follow_up TO vitanex_patient;
GRANT SELECT ON notification TO vitanex_patient, vitanex_clinician;

-- ---- Clinician writes (assigned patients only) ----
-- Alert state changes go through alert_status_history; a trigger syncs alert (no direct UPDATE on alert).
GRANT INSERT ON alert_status_history, clinical_review, clinical_note, follow_up, alert_rule TO vitanex_clinician;
GRANT USAGE ON SEQUENCE alert_status_history_history_id_seq, clinical_review_review_id_seq, clinical_note_note_id_seq,
                        follow_up_followup_id_seq, alert_rule_rule_id_seq TO vitanex_clinician;
GRANT UPDATE (status, completed_at, due_at, description) ON follow_up TO vitanex_clinician;
GRANT UPDATE (low_limit, high_limit, rule_parameters, severity, evaluation_window, escalation_delay_minutes, enabled, context_type, context_value) ON alert_rule TO vitanex_clinician;

CREATE POLICY ins_alert_status_history ON alert_status_history FOR INSERT TO vitanex_clinician
 WITH CHECK (changed_by_actor_type='CLINICIAN' AND changed_by_clinician_id=vitanex_clinician_identity()
             AND vitanex_is_assigned(vitanex_owner_alert(alert_id)));
CREATE POLICY ins_clinical_review ON clinical_review FOR INSERT TO vitanex_clinician
 WITH CHECK (clinician_id=vitanex_clinician_identity() AND vitanex_is_assigned(vitanex_owner_alert(alert_id)));
CREATE POLICY ins_clinical_note ON clinical_note FOR INSERT TO vitanex_clinician
 WITH CHECK (clinician_id=vitanex_clinician_identity() AND vitanex_is_assigned(patient_id));
CREATE POLICY ins_follow_up ON follow_up FOR INSERT TO vitanex_clinician
 WITH CHECK (clinician_id=vitanex_clinician_identity() AND vitanex_is_assigned(patient_id));
CREATE POLICY upd_follow_up ON follow_up FOR UPDATE TO vitanex_clinician
 USING (vitanex_is_assigned(patient_id)) WITH CHECK (vitanex_is_assigned(patient_id));
CREATE POLICY ins_alert_rule ON alert_rule FOR INSERT TO vitanex_clinician WITH CHECK (vitanex_is_assigned(vitanex_owner_alert_rule(plan_id)));
CREATE POLICY upd_alert_rule ON alert_rule FOR UPDATE TO vitanex_clinician
 USING (vitanex_is_assigned(vitanex_owner_alert_rule(plan_id))) WITH CHECK (vitanex_is_assigned(vitanex_owner_alert_rule(plan_id)));

-- ---- Notifications: recipient may mark their own message read (nothing else) ----
GRANT UPDATE (status, read_at) ON notification TO vitanex_patient, vitanex_clinician;
CREATE POLICY upd_notification_patient ON notification
FOR UPDATE TO vitanex_patient
USING (
    recipient_patient_id = vitanex_patient_identity()
    AND status = 'SENT'
)
WITH CHECK (
    recipient_patient_id = vitanex_patient_identity()
    AND status = 'READ'
);

CREATE POLICY upd_notification_clinician ON notification
FOR UPDATE TO vitanex_clinician
USING (
    recipient_clinician_id = vitanex_clinician_identity()
    AND status = 'SENT'
)
WITH CHECK (
    recipient_clinician_id = vitanex_clinician_identity()
    AND status = 'READ'
);
-- ---- System service: narrowly scoped permissions for clinical workers. ----
-- BYPASSRLS skips row policies, but does not grant table or sequence privileges.
REVOKE ALL ON
    scheduled_reading_occurrence, alert, notification, follow_up,
    alert_evidence, alert_status_history, alert_rule, clinical_review,
    patient, monitoring_plan, monitoring_schedule,
    vital_reading, blood_pressure_detail, reading_context
FROM vitanex_service;

REVOKE ALL ON SEQUENCE
    scheduled_reading_occurrence_occurrence_id_seq, alert_alert_id_seq,
    notification_notification_id_seq, follow_up_followup_id_seq,
    alert_evidence_evidence_id_seq, alert_status_history_history_id_seq
FROM vitanex_service;

-- Source data read by the alert evaluator and notification workers.
GRANT SELECT ON
    scheduled_reading_occurrence, follow_up, patient,
    monitoring_plan, monitoring_schedule, vital_reading,
    blood_pressure_detail, reading_context, alert_rule
TO vitanex_service;

-- Workers create/refresh alerts, but may only update the last-triggered timestamp.
GRANT SELECT, INSERT ON alert TO vitanex_service;
GRANT UPDATE (last_triggered_at) ON alert TO vitanex_service;

-- Workers create notifications and publish them to the in-app inbox.
GRANT SELECT, INSERT ON notification TO vitanex_service;
GRANT UPDATE (status, sent_at) ON notification TO vitanex_service;
GRANT INSERT ON alert_evidence TO vitanex_service;

GRANT USAGE ON SEQUENCE
    alert_alert_id_seq, notification_notification_id_seq,
    alert_evidence_evidence_id_seq
TO vitanex_service;
-- No DELETE grants for end users. clinical_note is clinician-only (no service access).
COMMIT;
