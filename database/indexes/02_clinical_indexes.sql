-- VitaNex clinical integrity indexes.
BEGIN;
-- No duplicate open alert episode for the same patient and primary rule
CREATE UNIQUE INDEX ux_alert_open_episode ON alert (patient_id, primary_rule_id) WHERE status <> 'RESOLVED';
-- The same reading cannot be cited twice as evidence for the same alert and rule
CREATE UNIQUE INDEX ux_alert_evidence_reading ON alert_evidence (alert_id, rule_id, reading_id) WHERE reading_id IS NOT NULL;
-- Duplicate-notification prevention: one message per (source, type, recipient)
CREATE UNIQUE INDEX ux_notification_alert ON notification
 (alert_id, notification_type, (recipient_patient_id IS NULL), COALESCE(recipient_patient_id, recipient_clinician_id)) WHERE alert_id IS NOT NULL;
CREATE UNIQUE INDEX ux_notification_occurrence ON notification
 (occurrence_id, notification_type, (recipient_patient_id IS NULL), COALESCE(recipient_patient_id, recipient_clinician_id)) WHERE occurrence_id IS NOT NULL;
CREATE UNIQUE INDEX ux_notification_device_event ON notification
 (device_event_id, notification_type, (recipient_patient_id IS NULL), COALESCE(recipient_patient_id, recipient_clinician_id)) WHERE device_event_id IS NOT NULL;
CREATE UNIQUE INDEX ux_notification_followup ON notification
 (followup_id, notification_type, (recipient_patient_id IS NULL), COALESCE(recipient_patient_id, recipient_clinician_id)) WHERE followup_id IS NOT NULL;
-- Optimize clinician notification inbox queries.
CREATE INDEX idx_notification_clinician_inbox
ON notification (
    recipient_clinician_id,
    created_at DESC
)
WHERE status IN ('PENDING', 'SENT');

COMMIT;