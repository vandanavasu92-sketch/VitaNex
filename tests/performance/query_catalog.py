"""SQL snapshots from integrated source; only illustrative fixture parameters substituted.
See provenance and role per case. Do not run on public/production databases.
"""

CASES = [
    ('PERF-01', 'vital_reading', """
SELECT
                        vr.reading_id,
                        vr.vital_type_id,
                        vt.vital_name,
                        vt.canonical_unit,
                        vr.numeric_value,
                        vr.raw_value,
                        bp.systolic,
                        bp.diastolic,
                        st.activity_date,
                        st.total_steps,
                        st.completeness_status,
                        st.activity_type,
                        sl.sleep_start,
                        sl.sleep_end,
                        sl.duration_minutes,
                        sl.session_type,
                        vr.recorded_at,
                        vr.received_at,
                        vr.source,
                        vr.quality_status
                    FROM public.vital_reading AS vr
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = vr.vital_type_id
                    LEFT JOIN public.blood_pressure_detail AS bp
                        ON bp.reading_id = vr.reading_id
                    LEFT JOIN public.step_aggregate AS st
                        ON st.reading_id = vr.reading_id
                    LEFT JOIN public.sleep_session AS sl
                        ON sl.reading_id = vr.reading_id
                    WHERE vr.patient_id = 1
                    ORDER BY vr.recorded_at DESC, vr.reading_id DESC
                    LIMIT 51
""", 'ix_vital_reading_patient_history', [('single', '(patient_id)'), ('composite', '(patient_id, recorded_at DESC, reading_id DESC)')]),
    ('PERF-02', 'device_status_history', """
SELECT
                        device_event_id, device_id, event_type,
                        occurred_at, received_at, event_details
                    FROM public.device_status_history
                    WHERE device_id = 1
                    ORDER BY occurred_at DESC, device_event_id DESC
                    LIMIT 50 OFFSET 0
""", 'ix_device_status_history_device_time', [('single', '(device_id)'), ('composite', '(device_id, occurred_at DESC, device_event_id DESC)')]),
    ('PERF-03', 'notification', """
SELECT notification_id,
                      notification_type,
                      priority,
                      title,
                      message,
                      status,
                      created_at,
                      sent_at,
                      read_at
               FROM notification
               WHERE recipient_patient_id = 1
                 AND status IN ('SENT', 'READ')
                 AND (NOT FALSE OR status = 'SENT')
               ORDER BY sent_at DESC NULLS LAST,
                        notification_id DESC
               LIMIT 100
""", None, [('single', '(recipient_patient_id)'), ('composite', '(recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC)'), ('partial', "(recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ')")]),
    ('PERF-04', 'notification', """
SELECT n.notification_id,
                          n.patient_id,
                          p.first_name || ' ' || p.last_name AS patient_name,
                          n.notification_type,
                          n.priority,
                          n.title,
                          n.message,
                          n.status,
                          n.created_at,
                          n.sent_at,
                          n.read_at
                   FROM notification n
                   LEFT JOIN patient p
                     ON p.patient_id = n.patient_id
                   WHERE n.recipient_clinician_id = 1
                     AND n.status IN ('SENT', 'READ')
                     AND (NOT FALSE OR n.status = 'SENT')
                   ORDER BY n.sent_at DESC NULLS LAST,
                            n.notification_id DESC
                   LIMIT 100 OFFSET 0
""", 'idx_notification_clinician_inbox', [('single', '(recipient_clinician_id)'), ('composite', '(recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC)'), ('partial', "(recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ')")]),
    ('PERF-05', 'vital_reading', """
WITH latest_readings AS (
            SELECT DISTINCT ON (vr.vital_type_id) vr.reading_id,vr.vital_type_id,
                vr.numeric_value,vr.raw_value,vr.recorded_at,vr.source,vr.quality_status
            FROM public.vital_reading vr WHERE vr.patient_id=1
            ORDER BY vr.vital_type_id,vr.recorded_at DESC,vr.reading_id DESC)
            SELECT vt.vital_type_id,vt.vital_name,vt.canonical_unit,lr.reading_id,
                lr.numeric_value,lr.raw_value,bp.systolic,bp.diastolic,lr.recorded_at,lr.source,lr.quality_status
            FROM public.vital_type vt LEFT JOIN latest_readings lr USING(vital_type_id)
            LEFT JOIN public.blood_pressure_detail bp ON bp.reading_id=lr.reading_id
            WHERE vt.category='CLINICAL' ORDER BY vt.vital_type_id
""", 'ix_vital_reading_patient_history', [('single', '(patient_id)'), ('composite', '(patient_id, vital_type_id, recorded_at DESC, reading_id DESC)')]),
    ('PERF-06', 'scheduled_reading_occurrence', """
WITH authorized_schedules AS MATERIALIZED (
            SELECT s.schedule_id
            FROM public.monitoring_plan p

            JOIN public.monitoring_schedule s
                USING (plan_id)
            WHERE p.patient_id = 1
        )
        SELECT
            COALESCE(sum(x.completed), 0)::bigint
                AS completed,
            COALESCE(sum(x.missed), 0)::bigint
                AS missed,
            COALESCE(sum(x.pending_due), 0)::bigint
                AS pending_due
        FROM authorized_schedules a
        JOIN public.monitoring_schedule s
            USING (schedule_id)
        CROSS JOIN LATERAL (
            SELECT
                count(*) FILTER (
                    WHERE o.status = 'COMPLETED'
                ) AS completed,
                count(*) FILTER (
                    WHERE o.status = 'MISSED'
                ) AS missed,
                count(*) FILTER (
                    WHERE o.status = 'PENDING'
                ) AS pending_due
            FROM public.scheduled_reading_occurrence o
            WHERE o.schedule_id = a.schedule_id
              AND o.status <> 'CANCELLED'
              AND o.due_at >= DATE '2026-09-01'::date
              AND o.due_at < (DATE '2026-09-16'::date + 1)
              AND o.due_at <= CURRENT_TIMESTAMP
        ) x
        WHERE TRUE

""", 'idx_occurrence_schedule_due', [('single', '(schedule_id)'), ('composite', '(schedule_id, due_at DESC, occurrence_id DESC)'), ('partial', "(schedule_id, due_at) WHERE status <> 'CANCELLED'")]),
    ('PERF-07', 'scheduled_reading_occurrence', """
WITH authorized_schedules AS MATERIALIZED (
                        SELECT
                            s.schedule_id,
                            s.plan_id,
                            s.vital_type_id
                        FROM public.monitoring_plan p
                        JOIN public.monitoring_schedule s
                            USING (plan_id)
                        WHERE p.patient_id = 1
                    )
                    SELECT
                        o.occurrence_id,
                        o.schedule_id,
                        a.plan_id,
                        a.vital_type_id,
                        vt.vital_name,
                        vt.canonical_unit,
                        o.due_at,
                        o.grace_deadline_at,
                        o.status
                    FROM authorized_schedules a
                    JOIN public.vital_type vt
                        USING (vital_type_id)
                    CROSS JOIN LATERAL (
                        SELECT
                            o.occurrence_id,
                            o.schedule_id,
                            o.due_at,
                            o.grace_deadline_at,
                            o.status
                        FROM public.scheduled_reading_occurrence o
                        WHERE o.schedule_id = a.schedule_id AND o.due_at >= DATE '2026-09-01'::date AND o.due_at < (DATE '2026-09-16'::date + 1)
                        ORDER BY
                            o.due_at DESC,
                            o.occurrence_id DESC
                        LIMIT 50
                    ) o
                    ORDER BY
                        o.due_at DESC,
                        o.occurrence_id DESC
                    LIMIT 50 OFFSET 0
""", 'idx_occurrence_schedule_due', [('single', '(schedule_id)'), ('composite', '(schedule_id, due_at DESC, occurrence_id DESC)')]),
    ('PERF-08', 'vital_reading', """
SELECT
                        vr.reading_id,
                        vr.vital_type_id,
                        vt.vital_name,
                        vt.canonical_unit,
                        vr.numeric_value,
                        vr.raw_value,
                        bp.systolic,
                        bp.diastolic,
                        st.activity_date,
                        st.total_steps,
                        st.completeness_status,
                        st.activity_type,
                        sl.sleep_start,
                        sl.sleep_end,
                        sl.duration_minutes,
                        sl.session_type,
                        vr.recorded_at,
                        vr.received_at,
                        vr.source,
                        vr.quality_status
                    FROM public.vital_reading AS vr
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = vr.vital_type_id
                    LEFT JOIN public.blood_pressure_detail AS bp
                        ON bp.reading_id = vr.reading_id
                    LEFT JOIN public.step_aggregate AS st
                        ON st.reading_id = vr.reading_id
                    LEFT JOIN public.sleep_session AS sl
                        ON sl.reading_id = vr.reading_id
                    WHERE vr.patient_id = 1 AND vr.vital_type_id = 8 AND st.activity_date >= DATE '2026-09-01' AND st.activity_date < DATE '2026-09-17'
                    ORDER BY vr.recorded_at DESC, vr.reading_id DESC
                    LIMIT 51
""", 'ix_vital_reading_patient_history', [('single', '(patient_id)'), ('composite', '(patient_id, vital_type_id, recorded_at DESC, reading_id DESC)')]),
    ('PERF-09', 'scheduled_reading_occurrence', """
SELECT
                o.occurrence_id,
                o.status,
                o.due_at,
                o.grace_deadline_at,
                p.patient_id,
                s.vital_type_id,
                COALESCE(
                    o.expected_source,
                    s.expected_source
                ) AS expected_source,
                CASE
                    WHEN o.expected_source IS NULL
                        THEN s.device_id
                    ELSE o.expected_device_id
                END AS expected_device_id
            FROM public.scheduled_reading_occurrence o
            JOIN public.monitoring_schedule s
                ON s.schedule_id = o.schedule_id
            JOIN public.monitoring_plan p
                ON p.plan_id = s.plan_id
            WHERE o.status IN ('PENDING', 'MISSED')
              AND o.due_at <= TIMESTAMPTZ '2026-09-17 00:00:00+00'
              AND EXISTS (
                  SELECT 1
                  FROM public.vital_reading r
                  WHERE r.patient_id = p.patient_id
                    AND r.vital_type_id = s.vital_type_id
                    AND r.quality_status = 'VALID'
                    AND r.recorded_at BETWEEN
                        o.due_at AND o.grace_deadline_at
                    AND r.received_at <= TIMESTAMPTZ '2026-09-17 00:00:00+00'
                    AND r.source = COALESCE(
                        o.expected_source,
                        s.expected_source
                    )
                    AND r.device_id IS NOT DISTINCT FROM (
                        CASE
                            WHEN o.expected_source IS NULL
                                THEN s.device_id
                            ELSE o.expected_device_id
                        END
                    )
                    AND NOT EXISTS (
                        SELECT 1
                        FROM public.scheduled_reading_occurrence m
                        WHERE m.matched_reading_id = r.reading_id
                    )
              )
            ORDER BY o.due_at, o.occurrence_id
""", None, [('composite', '(status, due_at, occurrence_id)'), ('partial', "(due_at, occurrence_id) WHERE status IN ('PENDING','MISSED')")]),
    ('PERF-10', 'scheduled_reading_occurrence', """
WITH authorized_schedules AS MATERIALIZED (
            SELECT s.schedule_id
            FROM public.monitoring_plan p
            JOIN public.patient pt ON pt.patient_id = p.patient_id
            JOIN public.monitoring_schedule s
                USING (plan_id)
            WHERE pt.clinician_id = 1
        )
        SELECT
            COALESCE(sum(x.completed), 0)::bigint
                AS completed,
            COALESCE(sum(x.missed), 0)::bigint
                AS missed,
            COALESCE(sum(x.pending_due), 0)::bigint
                AS pending_due
        FROM authorized_schedules a
        JOIN public.monitoring_schedule s
            USING (schedule_id)
        CROSS JOIN LATERAL (
            SELECT
                count(*) FILTER (
                    WHERE o.status = 'COMPLETED'
                ) AS completed,
                count(*) FILTER (
                    WHERE o.status = 'MISSED'
                ) AS missed,
                count(*) FILTER (
                    WHERE o.status = 'PENDING'
                ) AS pending_due
            FROM public.scheduled_reading_occurrence o
            WHERE o.schedule_id = a.schedule_id
              AND o.status <> 'CANCELLED'
              AND o.due_at >= DATE '2026-09-01'::date
              AND o.due_at < (DATE '2026-09-16'::date + 1)
              AND o.due_at <= CURRENT_TIMESTAMP
        ) x
        WHERE TRUE

""", 'idx_occurrence_schedule_due', [('single', '(schedule_id)'), ('composite', '(schedule_id, due_at DESC, occurrence_id DESC)')]),
]

CASE_CONTEXT = {'PERF-01': {'source': 'backend/api/vitals.py::fetch_vital_history', 'role': 'patient', 'identity': 1}, 'PERF-02': {'source': 'backend/api/devices.py::status-history', 'role': 'patient', 'identity': 1}, 'PERF-03': {'source': 'backend/api/clinical_workflows.py::patient_notifications', 'role': 'patient', 'identity': 1}, 'PERF-04': {'source': 'backend/api/clinical_workflows.py::list_notifications (clinician)', 'role': 'clinician', 'identity': 1}, 'PERF-05': {'source': 'backend/api/dashboard.py::patient_dashboard latest readings', 'role': 'patient', 'identity': 1}, 'PERF-06': {'source': 'backend/services/monitoring_adherence.py::calculate_monitoring_adherence (patient)', 'role': 'patient', 'identity': 1}, 'PERF-07': {'source': 'backend/api/monitoring.py::fetch_monitoring_occurrences', 'role': 'patient', 'identity': 1}, 'PERF-08': {'source': 'backend/api/vitals.py::fetch_vital_history (Steps measurement dates)', 'role': 'patient', 'identity': 1}, 'PERF-09': {'source': 'backend/services/occurrence_worker.py::evaluate_scheduled_occurrences (eligible read, not writes)', 'role': 'service', 'identity': 1}, 'PERF-10': {'source': 'backend/services/monitoring_adherence.py::calculate_monitoring_adherence (clinician)', 'role': 'clinician', 'identity': 1}}

# Additional integrated clinical query snapshots. Existing indexes retained.
CASES += [('PERF-11', 'alert_rule', "SELECT\n                   r.rule_id,\n                   r.plan_id,\n                   mp.patient_id,\n                   p.first_name || ' ' || p.last_name\n                       AS patient_name,\n                   mp.plan_name,\n                   mp.status AS plan_status,\n                   r.vital_type_id,\n                   vt.vital_name,\n                   vt.canonical_unit,\n                   r.rule_type,\n                   r.measured_component,\n                   r.context_type,\n                   r.context_value,\n                   r.low_limit,\n                   r.high_limit,\n                   r.rule_parameters,\n                   r.severity,\n                   r.evaluation_window,\n                   r.escalation_delay_minutes,\n                   r.enabled,\n                   r.created_at\n               FROM public.alert_rule r\n               JOIN public.monitoring_plan mp\n                   ON mp.plan_id = r.plan_id\n               JOIN public.patient p\n                   ON p.patient_id = mp.patient_id\n               JOIN public.vital_type vt\n                   ON vt.vital_type_id = r.vital_type_id\n               WHERE p.clinician_id = 1\n                 AND (NULL::bigint IS NULL\n                      OR mp.patient_id = NULL)\n                 AND (NULL::bigint IS NULL\n                      OR r.plan_id = NULL)\n                 AND (NULL::smallint IS NULL\n                      OR r.vital_type_id = NULL)\n                 AND (NULL::text IS NULL\n                      OR r.rule_type = NULL)\n                 AND (NULL::text IS NULL\n                      OR r.severity = NULL)\n                 AND (NULL::boolean IS NULL\n                      OR r.enabled = NULL)\n               ORDER BY\n                   mp.patient_id ASC,\n                   r.vital_type_id ASC,\n                   r.rule_id ASC\n               LIMIT 100 OFFSET 0", None, [('single', '(plan_id)'), ('composite', '(plan_id, vital_type_id, rule_id)')]), ('PERF-12', 'alert_rule', "SELECT\n                   r.rule_id,\n                   r.plan_id,\n                   mp.patient_id,\n                   p.first_name || ' ' || p.last_name\n                       AS patient_name,\n                   mp.plan_name,\n                   mp.status AS plan_status,\n                   r.vital_type_id,\n                   vt.vital_name,\n                   vt.canonical_unit,\n                   r.rule_type,\n                   r.measured_component,\n                   r.context_type,\n                   r.context_value,\n                   r.low_limit,\n                   r.high_limit,\n                   r.rule_parameters,\n                   r.severity,\n                   r.evaluation_window,\n                   r.escalation_delay_minutes,\n                   r.enabled,\n                   r.created_at\n               FROM public.alert_rule r\n               JOIN public.monitoring_plan mp\n                   ON mp.plan_id = r.plan_id\n               JOIN public.patient p\n                   ON p.patient_id = mp.patient_id\n               JOIN public.vital_type vt\n                   ON vt.vital_type_id = r.vital_type_id\n               WHERE p.clinician_id = 1\n                 AND (1::bigint IS NULL\n                      OR mp.patient_id = 1)\n                 AND (NULL::bigint IS NULL\n                      OR r.plan_id = NULL)\n                 AND (1::smallint IS NULL\n                      OR r.vital_type_id = 1)\n                 AND (NULL::text IS NULL\n                      OR r.rule_type = NULL)\n                 AND (NULL::text IS NULL\n                      OR r.severity = NULL)\n                 AND (TRUE::boolean IS NULL\n                      OR r.enabled = TRUE)\n               ORDER BY\n                   mp.patient_id ASC,\n                   r.vital_type_id ASC,\n                   r.rule_id ASC\n               LIMIT 100 OFFSET 0", None, [('single', '(plan_id)'), ('composite', '(plan_id, vital_type_id, rule_id)')]), ('PERF-13', 'clinical_review', "SELECT\n                   cr.review_id,\n                   cr.alert_id,\n                   a.patient_id,\n                   p.first_name || ' ' || p.last_name AS patient_name,\n                   cr.clinician_id,\n                   cr.reviewed_at,\n                   cr.review_outcome,\n                   cr.review_summary,\n                   a.vital_type_id,\n                   vt.vital_name,\n                   a.severity AS alert_severity,\n                   a.status AS alert_status\n               FROM public.clinical_review cr\n               JOIN public.alert a\n                   ON a.alert_id = cr.alert_id\n               JOIN public.patient p\n                   ON p.patient_id = a.patient_id\n               JOIN public.vital_type vt\n                   ON vt.vital_type_id = a.vital_type_id\n               WHERE p.clinician_id = 1\n                 AND (NULL::bigint IS NULL OR a.patient_id = NULL)\n                 AND (NULL::text IS NULL OR cr.review_outcome = NULL)\n               ORDER BY cr.reviewed_at DESC, cr.review_id DESC\n               LIMIT 100 OFFSET 0", None, [('single', '(alert_id)'), ('composite', '(alert_id, reviewed_at DESC, review_id DESC)'), ('time', '(reviewed_at DESC, review_id DESC)')]), ('PERF-14', 'clinical_review', "SELECT\n                   cr.review_id,\n                   cr.alert_id,\n                   a.patient_id,\n                   p.first_name || ' ' || p.last_name AS patient_name,\n                   cr.clinician_id,\n                   cr.reviewed_at,\n                   cr.review_outcome,\n                   cr.review_summary,\n                   a.vital_type_id,\n                   vt.vital_name,\n                   a.severity AS alert_severity,\n                   a.status AS alert_status\n               FROM public.clinical_review cr\n               JOIN public.alert a\n                   ON a.alert_id = cr.alert_id\n               JOIN public.patient p\n                   ON p.patient_id = a.patient_id\n               JOIN public.vital_type vt\n                   ON vt.vital_type_id = a.vital_type_id\n               WHERE p.clinician_id = 1\n                 AND (1::bigint IS NULL OR a.patient_id = 1)\n                 AND (NULL::text IS NULL OR cr.review_outcome = NULL)\n               ORDER BY cr.reviewed_at DESC, cr.review_id DESC\n               LIMIT 100 OFFSET 0", None, [('single', '(alert_id)'), ('composite', '(alert_id, reviewed_at DESC, review_id DESC)'), ('time', '(reviewed_at DESC, review_id DESC)')]), ('PERF-15', 'clinical_note', "SELECT\n                   n.note_id,\n                   n.patient_id,\n                   p.first_name || ' ' || p.last_name AS patient_name,\n                   n.clinician_id,\n                   n.review_id,\n                   n.note_type,\n                   n.note_text,\n                   n.note_details,\n                   n.created_at\n               FROM public.clinical_note n\n               JOIN public.patient p\n                   ON p.patient_id = n.patient_id\n               WHERE n.patient_id = 1\n                 AND p.clinician_id = 1\n                 AND (NULL::text IS NULL OR n.note_type = NULL)\n               ORDER BY n.created_at DESC, n.note_id DESC\n               LIMIT 100 OFFSET 0", None, [('single', '(patient_id)'), ('composite', '(patient_id, created_at DESC, note_id DESC)')]), ('PERF-16', 'follow_up', "SELECT\n                   f.followup_id,\n                   f.followup_type,\n                   f.description,\n                   f.assigned_at,\n                   f.due_at,\n                   f.status,\n                   f.completed_at,\n                   (\n                       f.status = 'OPEN'\n                       AND f.due_at < CURRENT_TIMESTAMP\n                   ) AS is_overdue\n               FROM public.follow_up f\n               WHERE f.patient_id = 1\n                 AND (\n                     NULL::text IS NULL\n                     OR f.status = NULL\n                 )\n                 AND (\n                     NOT FALSE\n                     OR (\n                         f.status = 'OPEN'\n                         AND f.due_at < CURRENT_TIMESTAMP\n                     )\n                 )\n               ORDER BY f.due_at DESC, f.followup_id DESC\n               LIMIT 100 OFFSET 0", None, [('single', '(patient_id)'), ('composite', '(patient_id, due_at DESC, followup_id DESC)'), ('partial', "(patient_id, due_at DESC, followup_id DESC) WHERE status='OPEN'")]), ('PERF-17', 'follow_up', "SELECT\n                   f.followup_id,\n                   f.followup_type,\n                   f.description,\n                   f.assigned_at,\n                   f.due_at,\n                   f.status,\n                   f.completed_at,\n                   (\n                       f.status = 'OPEN'\n                       AND f.due_at < CURRENT_TIMESTAMP\n                   ) AS is_overdue\n               FROM public.follow_up f\n               WHERE f.patient_id = 4\n                 AND (\n                     'OPEN'::text IS NULL\n                     OR f.status = 'OPEN'\n                 )\n                 AND (\n                     NOT TRUE\n                     OR (\n                         f.status = 'OPEN'\n                         AND f.due_at < CURRENT_TIMESTAMP\n                     )\n                 )\n               ORDER BY f.due_at DESC, f.followup_id DESC\n               LIMIT 100 OFFSET 0", None, [('single', '(patient_id)'), ('composite', '(patient_id, due_at DESC, followup_id DESC)'), ('partial', "(patient_id, due_at DESC, followup_id DESC) WHERE status='OPEN'")]), ('PERF-18', 'alert', "SELECT\n                   a.alert_id,\n                   a.patient_id,\n                   p.first_name || ' ' || p.last_name AS patient_name,\n                   a.vital_type_id,\n                   vt.vital_name,\n                   a.severity,\n                   a.status,\n                   a.triggered_at,\n                   a.last_triggered_at,\n                   a.acknowledged_at,\n                   a.resolved_at\n               FROM public.alert a\n               JOIN public.patient p\n                   ON p.patient_id = a.patient_id\n               JOIN public.vital_type vt\n                   ON vt.vital_type_id = a.vital_type_id\n               WHERE p.clinician_id = 1\n                 AND (NULL::bigint IS NULL OR a.patient_id = NULL)\n                 AND (\n                     (NULL::text IS NOT NULL AND a.status = NULL)\n                     OR\n                     (NULL::text IS NULL\n                      AND (FALSE OR a.status <> 'RESOLVED'))\n                 )\n               ORDER BY\n                   CASE a.severity\n                       WHEN 'CRITICAL' THEN 1\n                       WHEN 'HIGH' THEN 2\n                       WHEN 'MEDIUM' THEN 3\n                       ELSE 4\n                   END,\n                   a.triggered_at ASC,\n                   a.alert_id ASC\n               LIMIT 100 OFFSET 0", None, [('single', '(patient_id)'), ('partial', "(patient_id, triggered_at, alert_id) WHERE status <> 'RESOLVED'")]), ('PERF-19', 'patient', 'SELECT patient_id, first_name, last_name,\n                           email, clinician_id\n                    FROM public.patient\n                    ORDER BY patient_id', None, [('single', '(clinician_id)'), ('composite', '(clinician_id, patient_id)')]), ('PERF-20', 'vital_reading', "SELECT vr.reading_id, vr.patient_id, vr.vital_type_id, vr.numeric_value,\n                      vr.recorded_at, vr.received_at, bp.systolic, bp.diastolic,\n                      p.clinician_id\n               FROM vital_reading vr JOIN patient p ON p.patient_id=vr.patient_id\n               LEFT JOIN blood_pressure_detail bp ON bp.reading_id=vr.reading_id\n               WHERE vr.quality_status='VALID' AND vr.vital_type_id BETWEEN 1 AND 7\n                 AND vr.reading_id > 0\n               ORDER BY vr.reading_id LIMIT 500", None, [('partial', "(reading_id) WHERE quality_status='VALID' AND vital_type_id BETWEEN 1 AND 7")]), ('PERF-21', 'alert_rule', "SELECT r.* FROM alert_rule r JOIN monitoring_plan mp ON mp.plan_id=r.plan_id\n                   WHERE mp.patient_id=1 AND mp.status='ACTIVE' AND r.vital_type_id=1 AND r.enabled\n                   ORDER BY r.rule_id", None, [('single', '(plan_id)'), ('composite', '(plan_id, vital_type_id, rule_id)'), ('partial', '(plan_id, vital_type_id, rule_id) WHERE enabled')]), ('PERF-22', 'follow_up', "SELECT f.*, p.first_name || ' ' || p.last_name AS patient_name\n               FROM follow_up f JOIN patient p ON p.patient_id=f.patient_id\n               WHERE (NULL::bigint IS NULL OR f.patient_id=NULL)\n                 AND ('OPEN'::text IS NULL OR f.status='OPEN')\n                 AND (NOT TRUE OR (f.status='OPEN' AND f.due_at < now()))\n               ORDER BY f.due_at ASC LIMIT 100 OFFSET 0", None, [('single', '(due_at)'), ('partial', "(due_at, patient_id) WHERE status='OPEN'")]), ('PERF-23', 'vital_reading', "SELECT v.reading_id,v.recorded_at,v.numeric_value,b.systolic,b.diastolic\n        FROM public.vital_reading v LEFT JOIN public.blood_pressure_detail b ON b.reading_id=v.reading_id\n        WHERE v.patient_id=1 AND v.vital_type_id=1 AND v.quality_status='VALID'\n          AND v.recorded_at BETWEEN TIMESTAMPTZ '2026-09-01 00:00:00+00' AND TIMESTAMPTZ '2026-09-17 00:00:00+00'\n        ORDER BY v.recorded_at DESC,v.reading_id DESC LIMIT 201", None, [('composite', '(patient_id, vital_type_id, recorded_at DESC, reading_id DESC)'), ('partial', "(patient_id, vital_type_id, recorded_at DESC, reading_id DESC) WHERE quality_status='VALID'")])]
CASE_CONTEXT.update({'PERF-11': {'source': 'backend/api/clinical_workflows.py::list_alert_rules', 'role': 'clinician', 'identity': 1}, 'PERF-12': {'source': 'backend/api/clinical_workflows.py::list_alert_rules', 'role': 'clinician', 'identity': 1}, 'PERF-13': {'source': 'backend/api/clinical_workflows.py::_fetch_clinical_reviews', 'role': 'clinician', 'identity': 1}, 'PERF-14': {'source': 'backend/api/clinical_workflows.py::_fetch_clinical_reviews', 'role': 'clinician', 'identity': 1}, 'PERF-15': {'source': 'backend/api/clinical_workflows.py::list_patient_clinical_notes', 'role': 'clinician', 'identity': 1}, 'PERF-16': {'source': 'backend/api/clinical_workflows.py::patient_follow_ups', 'role': 'patient', 'identity': 1}, 'PERF-17': {'source': 'backend/api/clinical_workflows.py::patient_follow_ups', 'role': 'patient', 'identity': 4}, 'PERF-18': {'source': 'backend/api/clinical_workflows.py::list_alerts', 'role': 'clinician', 'identity': 1}, 'PERF-19': {'source': 'backend/api/clinicians.py::get_assigned_patients', 'role': 'clinician', 'identity': 1}, 'PERF-20': {'source': 'backend/services/alert_engine.py::evaluate_recent_readings', 'role': 'service', 'identity': 1}, 'PERF-21': {'source': 'backend/services/alert_engine.py::evaluate_recent_readings', 'role': 'service', 'identity': 1}, 'PERF-22': {'source': 'backend/api/clinical_workflows.py::list_follow_ups', 'role': 'clinician', 'identity': 1}, 'PERF-23': {'source': 'backend/api/dashboard.py::_trend', 'role': 'clinician', 'identity': 1}})
