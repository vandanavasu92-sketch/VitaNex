\timing on
EXPLAIN (ANALYZE, BUFFERS)
SELECT a.alert_id, a.patient_id, a.severity, a.status, a.triggered_at
FROM alert a
JOIN patient p ON p.patient_id=a.patient_id
WHERE p.clinician_id=1 AND a.status <> 'RESOLVED'
ORDER BY CASE a.severity WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 3 ELSE 4 END,
         a.triggered_at;

EXPLAIN (ANALYZE, BUFFERS)
SELECT a.alert_id, a.status, a.triggered_at, cr.review_id, cr.review_outcome,
       f.followup_id, f.status AS followup_status, f.due_at
FROM alert a
LEFT JOIN clinical_review cr ON cr.alert_id=a.alert_id
LEFT JOIN follow_up f ON f.review_id=cr.review_id
WHERE a.patient_id=1
ORDER BY a.triggered_at DESC;

EXPLAIN (ANALYZE, BUFFERS)
SELECT notification_id, notification_type, priority, created_at
FROM notification
WHERE recipient_clinician_id=1 AND status IN ('PENDING','SENT')
ORDER BY created_at DESC;

EXPLAIN (ANALYZE, BUFFERS)
SELECT followup_id, patient_id, due_at, description
FROM follow_up
WHERE status='OPEN' AND due_at < now()
ORDER BY due_at;

EXPLAIN (ANALYZE, BUFFERS)
SELECT note_id, patient_id, created_at, note_details
FROM clinical_note
WHERE note_details @> '{"demo": true}'::jsonb
ORDER BY created_at DESC;
