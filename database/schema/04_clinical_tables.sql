-- scheduled_reading_occurrence is included because notification references it.
-- Confirm that this table is not already defined elsewhere before applying this schema.
-- Run AFTER the upstream user, patient, vital type, vital reading, and monitoring schedule tables exist.
BEGIN;

CREATE TABLE scheduled_reading_occurrence (
 occurrence_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 schedule_id BIGINT NOT NULL REFERENCES monitoring_schedule(schedule_id),
 due_at TIMESTAMPTZ NOT NULL,
 grace_deadline_at TIMESTAMPTZ NOT NULL,
 expected_source VARCHAR(10)
    CHECK (expected_source IN ('MANUAL', 'DEVICE')),

expected_device_id BIGINT REFERENCES device(device_id),

escalation_delay_minutes INTEGER
    CHECK (escalation_delay_minutes > 0),

CONSTRAINT ck_occurrence_expected_source CHECK (
    (
        expected_source IS NULL
        AND expected_device_id IS NULL
    )
    OR (
        expected_source IS NOT NULL
        AND (
            (
                expected_source = 'MANUAL'
                AND expected_device_id IS NULL
            )
            OR (
                expected_source = 'DEVICE'
                AND expected_device_id IS NOT NULL
            )
        )
    )
),
 status VARCHAR(10) NOT NULL DEFAULT 'PENDING'
    CHECK (status IN ('PENDING', 'COMPLETED', 'MISSED', 'CANCELLED')),
 matched_reading_id BIGINT UNIQUE REFERENCES vital_reading(reading_id),
 completed_at TIMESTAMPTZ,
 missed_at TIMESTAMPTZ,
 last_evaluated_at TIMESTAMPTZ,
 CONSTRAINT ck_occurrence_grace CHECK (grace_deadline_at >= due_at),
 CONSTRAINT ck_occurrence_missed_after_grace CHECK (missed_at IS NULL OR missed_at >= grace_deadline_at),
 -- COMPLETED with missed_at set = marked missed first, then reconciled by a late reading
 CONSTRAINT ck_occurrence_state CHECK (
    (
        status IN ('PENDING', 'CANCELLED')
        AND matched_reading_id IS NULL
        AND completed_at IS NULL
        AND missed_at IS NULL
    )
    OR
    (
        status = 'MISSED'
        AND matched_reading_id IS NULL
        AND completed_at IS NULL
        AND missed_at IS NOT NULL
    )
    OR
    (
        status = 'COMPLETED'
        AND matched_reading_id IS NOT NULL
        AND completed_at IS NOT NULL
    ))
);

-- Prevent duplicate non-cancelled occurrences for a scheduled time.
CREATE UNIQUE INDEX uq_occurrence_slot
ON scheduled_reading_occurrence (schedule_id, due_at)
WHERE status <> 'CANCELLED';

CREATE TABLE alert_rule (
 rule_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 plan_id BIGINT NOT NULL REFERENCES monitoring_plan(plan_id),
 vital_type_id SMALLINT NOT NULL REFERENCES vital_type(vital_type_id),
 rule_type VARCHAR(20) NOT NULL CHECK (rule_type IN ('THRESHOLD','TREND_CONSECUTIVE','BASELINE_DEVIATION','PERSISTENCE')),
 measured_component VARCHAR(10) CHECK (measured_component IN ('SYSTOLIC','DIASTOLIC')),
 context_type VARCHAR(30),
 context_value VARCHAR(30),
 low_limit NUMERIC(10,2),
 high_limit NUMERIC(10,2),
 rule_parameters JSONB,
 severity VARCHAR(10) NOT NULL CHECK (severity IN ('LOW','MEDIUM','HIGH','CRITICAL')),
 evaluation_window INTERVAL,
 escalation_delay_minutes INTEGER CHECK (escalation_delay_minutes > 0),
 enabled BOOLEAN NOT NULL DEFAULT TRUE,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 CONSTRAINT ck_rule_clinical_type CHECK (vital_type_id BETWEEN 1 AND 7),   -- steps/sleep are informational
 CONSTRAINT ck_rule_component CHECK ((vital_type_id=1 AND measured_component IS NOT NULL) OR (vital_type_id<>1 AND measured_component IS NULL)),
 CONSTRAINT ck_rule_context_pair CHECK ((context_type IS NULL) = (context_value IS NULL)),
 CONSTRAINT ck_rule_threshold CHECK (rule_type<>'THRESHOLD' OR ((low_limit IS NOT NULL OR high_limit IS NOT NULL) AND evaluation_window IS NULL)),
 CONSTRAINT ck_rule_limits_order CHECK (low_limit IS NULL OR high_limit IS NULL OR low_limit < high_limit),
 CONSTRAINT ck_rule_nonthreshold CHECK (rule_type='THRESHOLD' OR rule_parameters IS NOT NULL),
 CONSTRAINT ck_rule_window CHECK (rule_type NOT IN ('BASELINE_DEVIATION','PERSISTENCE') OR evaluation_window IS NOT NULL)
 -- context validity is checked by trigger trg_alert_rule_context (needs Member 2's vitanex_is_valid_context)
);

CREATE TABLE alert (
 alert_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
 vital_type_id SMALLINT NOT NULL REFERENCES vital_type(vital_type_id),
 primary_rule_id BIGINT NOT NULL REFERENCES alert_rule(rule_id),
 clinician_id BIGINT NOT NULL REFERENCES clinician(clinician_id),
 severity VARCHAR(10) NOT NULL CHECK (severity IN ('LOW','MEDIUM','HIGH','CRITICAL')),
 status VARCHAR(12) NOT NULL DEFAULT 'NEW' CHECK (status IN ('NEW','ACKNOWLEDGED','IN_REVIEW','RESOLVED')),
 triggered_at TIMESTAMPTZ NOT NULL,
 last_triggered_at TIMESTAMPTZ NOT NULL,
 acknowledged_at TIMESTAMPTZ,
 resolved_at TIMESTAMPTZ,
 CONSTRAINT ck_alert_last_trigger CHECK (last_triggered_at >= triggered_at),
 CONSTRAINT ck_alert_state CHECK (
  (status='NEW' AND acknowledged_at IS NULL AND resolved_at IS NULL) OR
  (status IN ('ACKNOWLEDGED','IN_REVIEW') AND acknowledged_at IS NOT NULL AND resolved_at IS NULL) OR
  (status='RESOLVED' AND resolved_at IS NOT NULL)),
 CONSTRAINT ck_alert_times CHECK ((acknowledged_at IS NULL OR acknowledged_at >= triggered_at) AND (resolved_at IS NULL OR resolved_at >= triggered_at))
);

CREATE TABLE alert_evidence (
 evidence_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 alert_id BIGINT NOT NULL REFERENCES alert(alert_id),
 reading_id BIGINT REFERENCES vital_reading(reading_id),
 rule_id BIGINT NOT NULL REFERENCES alert_rule(rule_id),
 evidence_type VARCHAR(15) NOT NULL CHECK (evidence_type IN ('THRESHOLD','TREND','BASELINE','PERSISTENCE')),
 observed_value NUMERIC(10,2),
 baseline_value NUMERIC(10,2),
 deviation_value NUMERIC(10,2),
 evidence_details JSONB,
 evaluated_at TIMESTAMPTZ NOT NULL,
 CONSTRAINT ck_evidence_shape CHECK (
  (evidence_type IN ('THRESHOLD','TREND','PERSISTENCE') AND reading_id IS NOT NULL) OR
  (evidence_type='BASELINE' AND observed_value IS NOT NULL AND baseline_value IS NOT NULL))
);

CREATE TABLE alert_status_history (
 history_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 alert_id BIGINT NOT NULL REFERENCES alert(alert_id),
 previous_status VARCHAR(12) CHECK (previous_status IN ('NEW','ACKNOWLEDGED','IN_REVIEW','RESOLVED')),
 new_status VARCHAR(12) NOT NULL CHECK (new_status IN ('NEW','ACKNOWLEDGED','IN_REVIEW','RESOLVED')),
 changed_at TIMESTAMPTZ NOT NULL,
 changed_by_actor_type VARCHAR(10) NOT NULL CHECK (changed_by_actor_type IN ('SYSTEM','CLINICIAN')),
 changed_by_clinician_id BIGINT REFERENCES clinician(clinician_id),
 change_reason TEXT,
 CONSTRAINT ck_history_actor CHECK ((changed_by_actor_type='CLINICIAN' AND changed_by_clinician_id IS NOT NULL) OR (changed_by_actor_type='SYSTEM' AND changed_by_clinician_id IS NULL)),
 CONSTRAINT ck_history_initial CHECK ((previous_status IS NULL) = (new_status='NEW'))
);

CREATE TABLE clinical_review (
 review_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 alert_id BIGINT NOT NULL REFERENCES alert(alert_id),
 clinician_id BIGINT NOT NULL REFERENCES clinician(clinician_id),
 reviewed_at TIMESTAMPTZ NOT NULL,
 review_outcome VARCHAR(25) NOT NULL CHECK (review_outcome IN ('NO_ACTION_NEEDED','CONTINUE_MONITORING','FOLLOW_UP_REQUIRED','PATIENT_CONTACTED','FALSE_ALARM')),
 review_summary TEXT
);

CREATE TABLE clinical_note (
 note_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
 clinician_id BIGINT NOT NULL REFERENCES clinician(clinician_id),
 review_id BIGINT REFERENCES clinical_review(review_id),
 note_type VARCHAR(20) NOT NULL CHECK (note_type IN ('OBSERVATION','ASSESSMENT','PLAN','PATIENT_CONTACT','GENERAL')),
 note_text TEXT NOT NULL,
 note_details JSONB,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE follow_up (
 followup_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
 clinician_id BIGINT NOT NULL REFERENCES clinician(clinician_id),
 review_id BIGINT REFERENCES clinical_review(review_id),
 followup_type VARCHAR(25) NOT NULL CHECK (followup_type IN ('PATIENT_CALL','REMEASURE','MEDICATION_REVIEW','APPOINTMENT','DEVICE_CHECK','OTHER')),
 description TEXT NOT NULL,
 assigned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 due_at TIMESTAMPTZ NOT NULL,
 status VARCHAR(10) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','COMPLETED','CANCELLED')),
 completed_at TIMESTAMPTZ,
 CONSTRAINT ck_followup_due CHECK (due_at >= assigned_at),
 CONSTRAINT ck_followup_state CHECK ((status='COMPLETED' AND completed_at IS NOT NULL) OR (status<>'COMPLETED' AND completed_at IS NULL))
);

CREATE TABLE notification (
 notification_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 patient_id BIGINT NOT NULL REFERENCES patient(patient_id),
 recipient_patient_id BIGINT REFERENCES patient(patient_id),
 recipient_clinician_id BIGINT REFERENCES clinician(clinician_id),
 notification_type VARCHAR(30) NOT NULL CHECK (notification_type IN ('UPCOMING_READING','DEVICE_SYNC_OK','READING_OVERDUE','MISSED_READING_ESCALATION','ADHERENCE_ALERT','DEVICE_ISSUE','DEVICE_RECONNECTED','CLINICAL_ALERT','ALERT_ESCALATION','FOLLOWUP_DUE','FOLLOWUP_OVERDUE')),
 priority VARCHAR(10) NOT NULL DEFAULT 'NORMAL' CHECK (priority IN ('LOW','NORMAL','HIGH','URGENT')),
 title VARCHAR(150) NOT NULL,
 message TEXT NOT NULL,
 alert_id BIGINT REFERENCES alert(alert_id),
 occurrence_id BIGINT REFERENCES scheduled_reading_occurrence(occurrence_id),
 device_event_id BIGINT REFERENCES device_status_history(device_event_id),
 followup_id BIGINT REFERENCES follow_up(followup_id),
 status VARCHAR(10) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SENT','READ','CANCELLED')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 sent_at TIMESTAMPTZ,
 read_at TIMESTAMPTZ,
 CONSTRAINT ck_notif_one_recipient CHECK (num_nonnulls(recipient_patient_id, recipient_clinician_id) = 1),
 CONSTRAINT ck_notif_patient_recipient CHECK (recipient_patient_id IS NULL OR recipient_patient_id = patient_id),
 CONSTRAINT ck_notif_sources CHECK (num_nonnulls(alert_id, occurrence_id, device_event_id, followup_id) <= 1
   OR (occurrence_id IS NOT NULL AND device_event_id IS NOT NULL AND alert_id IS NULL AND followup_id IS NULL)),
 CONSTRAINT ck_notif_type_source CHECK (
  notification_type IN ('UPCOMING_READING','DEVICE_SYNC_OK') OR
  (notification_type IN ('CLINICAL_ALERT','ALERT_ESCALATION') AND alert_id IS NOT NULL) OR
  (notification_type IN ('READING_OVERDUE','MISSED_READING_ESCALATION','ADHERENCE_ALERT') AND occurrence_id IS NOT NULL) OR
  (notification_type IN ('DEVICE_ISSUE','DEVICE_RECONNECTED') AND device_event_id IS NOT NULL) OR
  (notification_type IN ('FOLLOWUP_DUE','FOLLOWUP_OVERDUE') AND followup_id IS NOT NULL)),
 CONSTRAINT ck_notif_state CHECK (
  (status IN ('PENDING','CANCELLED') AND read_at IS NULL) OR
  (status='SENT' AND sent_at IS NOT NULL AND read_at IS NULL) OR
  (status='READ' AND sent_at IS NOT NULL AND read_at IS NOT NULL AND read_at >= sent_at))
);

COMMIT;
