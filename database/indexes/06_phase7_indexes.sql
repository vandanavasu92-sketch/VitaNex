CREATE INDEX idx_notification_patient_delivered ON public.notification (recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_notification_clinician_delivered ON public.notification (recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_alert_rule_plan ON public.alert_rule (plan_id);
CREATE INDEX idx_followup_patient_open ON public.follow_up (patient_id, due_at DESC, followup_id DESC) WHERE status='OPEN';
