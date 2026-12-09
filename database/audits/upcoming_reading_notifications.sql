-- Read-only review of upcoming-reading links and identical visible legacy rows.
-- A matching template or delivery timestamp cannot establish an occurrence link.
BEGIN TRANSACTION READ ONLY;

WITH reminders AS (
    SELECT n.recipient_patient_id, n.recipient_clinician_id, n.status,
           CASE WHEN n.occurrence_id IS NULL THEN 'UNLINKED'
                WHEN p.patient_id = n.patient_id THEN 'LINKED_TO_SAME_PATIENT'
                ELSE 'LINK_MISMATCH'
           END AS association
    FROM public.notification n
    LEFT JOIN public.scheduled_reading_occurrence o USING (occurrence_id)
    LEFT JOIN public.monitoring_schedule s USING (schedule_id)
    LEFT JOIN public.monitoring_plan p USING (plan_id)
    WHERE n.notification_type = 'UPCOMING_READING'
)
SELECT CASE WHEN recipient_patient_id IS NULL THEN 'CLINICIAN' ELSE 'PATIENT' END AS recipient_role,
       status, association, count(*) AS reminders
FROM reminders
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;

WITH legacy AS (
    SELECT notification_id, patient_id, recipient_patient_id, recipient_clinician_id,
           title, message, priority, status, sent_at, created_at, read_at,
           count(*) OVER (
               PARTITION BY patient_id, recipient_patient_id, recipient_clinician_id,
                            title, message, priority, status, sent_at, read_at
           ) AS identical_visible_rows
    FROM public.notification
    WHERE notification_type = 'UPCOMING_READING' AND occurrence_id IS NULL
)
SELECT notification_id, patient_id, recipient_patient_id, recipient_clinician_id,
       priority, status, created_at, sent_at, read_at, identical_visible_rows,
       CASE WHEN title = 'Upcoming reading reminder' AND priority = 'LOW'
                 AND message = 'Please complete your next scheduled reading.'
            THEN 'MATCHES_LEGACY_SEED_TEMPLATE'
            ELSE 'UNLINKED_REQUIRES_INDEPENDENT_PROVENANCE'
       END AS association_assessment,
       'KEEP_EXISTING_RECORD' AS proposed_action
FROM legacy
ORDER BY identical_visible_rows DESC, patient_id, notification_id;

ROLLBACK;
