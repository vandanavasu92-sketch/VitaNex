"""Phase 5 read-only patient and clinician dashboard summaries.

Existing JWT dependencies, API database login and RLS are retained.
No worker or schema changes. Dates and reporting windows use UTC.
"""
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.auth.security import get_current_patient, get_current_clinician
from backend.db.connection import get_api_connection
from backend.services.monitoring_adherence import calculate_monitoring_adherence
from backend.services.patient_messages import describe_demo_follow_up, fetch_patient_notifications

router = APIRouter()


def _one(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchone()


def _all(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchall()


def _context(cur, role, identity):
    # Role names are fixed by these two route handlers, never user input.
    if role == 'patient':
        cur.execute('SET LOCAL ROLE vitanex_patient')
        cur.execute("SELECT set_config('app.patient_id', %s, true), set_config('app.clinician_id', '', true)", (str(identity),))
    elif role == 'clinician':
        cur.execute('SET LOCAL ROLE vitanex_clinician')
        cur.execute("SELECT set_config('app.clinician_id', %s, true), set_config('app.patient_id', '', true)", (str(identity),))
    else:
        raise ValueError('Unsupported dashboard role')
    cur.execute("SET LOCAL TIME ZONE 'UTC'")


def _notifications(cur, role, identity, limit):
    # Delivered notifications only. PENDING is not yet visible in this summary.
    recipient = {'patient': 'recipient_patient_id', 'clinician': 'recipient_clinician_id'}[role]
    count = _one(cur, f"""SELECT count(*) AS unread_count FROM public.notification
        WHERE {recipient}=%s AND status='SENT'""", (identity,))
    if role == 'patient':
        return {**count, 'recent': fetch_patient_notifications(cur, identity, limit, include_patient_id=True)}
    recent = _all(cur, f"""SELECT notification_id, patient_id, notification_type,
        priority, title, message, status, created_at, sent_at, read_at
        FROM public.notification WHERE {recipient}=%s AND status IN ('SENT','READ')
        ORDER BY sent_at DESC NULLS LAST, notification_id DESC LIMIT %s""", (identity, limit))
    return {**count, 'recent': recent}


def _window(cur, start, end):
    today = _one(cur, 'SELECT CURRENT_DATE AS today')['today']
    if (start is None) != (end is None):
        raise HTTPException(422, 'Provide both adherence_from and adherence_to, or neither')
    start, end = (today - timedelta(days=29), today) if start is None else (start, end)
    if start > end or end > today or (end-start).days > 365:
        raise HTTPException(422, 'Adherence dates must be ordered, not in the future, and at most 366 days inclusive')
    return start, end


@router.get('/patients/me/dashboard', tags=['Patient Dashboard'])
def get_patient_dashboard(
    adherence_from: date | None = Query(default=None),
    adherence_to: date | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
    patient_id: int = Depends(get_current_patient),
):
    """Read-only summary; adherence dates are inclusive UTC calendar dates."""
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _context(cur, 'patient', patient_id)
        start, end = _window(cur, adherence_from, adherence_to)
        patient = _one(cur, """SELECT p.patient_id,p.first_name,p.last_name,
            c.clinician_id,c.first_name AS clinician_first_name,
            c.last_name AS clinician_last_name,c.specialty AS clinician_specialty
            FROM public.patient p JOIN public.clinician c ON c.clinician_id=p.clinician_id
            WHERE p.patient_id=%s""", (patient_id,))
        if patient is None:
            raise HTTPException(404, 'Patient profile not found')

        # Keep the previously tested seven-vital response contract, including nulls.
        latest = _all(cur, """WITH latest_readings AS (
            SELECT DISTINCT ON (vr.vital_type_id) vr.reading_id,vr.vital_type_id,
                vr.numeric_value,vr.raw_value,vr.recorded_at,vr.source,vr.quality_status
            FROM public.vital_reading vr WHERE vr.patient_id=%s
            ORDER BY vr.vital_type_id,vr.recorded_at DESC,vr.reading_id DESC)
            SELECT vt.vital_type_id,vt.vital_name,vt.canonical_unit,lr.reading_id,
                lr.numeric_value,lr.raw_value,bp.systolic,bp.diastolic,lr.recorded_at,lr.source,lr.quality_status
            FROM public.vital_type vt LEFT JOIN latest_readings lr USING(vital_type_id)
            LEFT JOIN public.blood_pressure_detail bp ON bp.reading_id=lr.reading_id
            WHERE vt.category='CLINICAL' ORDER BY vt.vital_type_id""", (patient_id,))

        # Prefer the stored ACTIVE plan; otherwise show the latest historical plan.
        # effective_status is display-only, never written to the database.
        plan = _one(cur, """SELECT plan_id,plan_name,start_date,end_date,status,
            CASE WHEN status<>'ACTIVE' THEN status
                 WHEN start_date>(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date THEN 'NOT_STARTED'
                 WHEN end_date<(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date THEN 'EXPIRED'
                 ELSE 'ACTIVE' END AS effective_status
            FROM public.monitoring_plan WHERE patient_id=%s
            ORDER BY (status='ACTIVE') DESC,start_date DESC,plan_id DESC LIMIT 1""", (patient_id,))
        schedules, next_reading = [], None
        if plan and plan['effective_status'] == 'ACTIVE':
            schedules = _all(cur, """SELECT s.schedule_id,s.vital_type_id,vt.vital_name,
                vt.canonical_unit,s.frequency_type,s.scheduled_time,s.days_of_week,
                s.interval_minutes,s.grace_period_minutes,s.expected_source,s.device_id,s.effective_from
                FROM public.monitoring_schedule s JOIN public.vital_type vt USING(vital_type_id)
                WHERE s.plan_id=%s AND s.schedule_status='ACTIVE' ORDER BY s.schedule_id""", (plan['plan_id'],))
            next_reading = _one(cur, """SELECT o.occurrence_id,o.schedule_id,o.due_at,
                o.grace_deadline_at,s.vital_type_id,vt.vital_name,s.expected_source,s.device_id
                FROM public.scheduled_reading_occurrence o
                JOIN public.monitoring_schedule s USING(schedule_id)
                JOIN public.monitoring_plan p USING(plan_id)
                JOIN public.vital_type vt USING(vital_type_id)
                WHERE p.patient_id=%s AND p.plan_id=%s AND s.schedule_status='ACTIVE'
                  AND o.status='PENDING' AND o.due_at>=CURRENT_TIMESTAMP
                  AND (o.due_at AT TIME ZONE 'UTC')::date>=p.start_date
                  AND (p.end_date IS NULL OR (o.due_at AT TIME ZONE 'UTC')::date<=p.end_date)
                ORDER BY o.due_at,o.occurrence_id LIMIT 1""", (patient_id, plan['plan_id']))

        # Historical adherence is independent of the current stored plan status.
        adherence = calculate_monitoring_adherence(
            cur, start, end, patient_id=patient_id
        )

        devices = _all(cur, """SELECT device_id,device_type,device_name,current_status,
            battery_level,last_sync_at,sync_timeout_minutes FROM public.device
            WHERE patient_id=%s ORDER BY device_id""", (patient_id,))
        alerts = _all(cur, """SELECT a.alert_id,a.vital_type_id,vt.vital_name,a.severity,a.status,
            a.triggered_at,a.last_triggered_at FROM public.alert a JOIN public.vital_type vt USING(vital_type_id)
            WHERE a.patient_id=%s AND a.status<>'RESOLVED'
            ORDER BY a.last_triggered_at DESC,a.alert_id DESC LIMIT %s""", (patient_id, limit))
        followups = _all(cur, """SELECT followup_id,followup_type,description,assigned_at,due_at,status,
            (due_at<CURRENT_TIMESTAMP) AS is_overdue FROM public.follow_up
            WHERE patient_id=%s AND status='OPEN' ORDER BY due_at,followup_id LIMIT %s""", (patient_id, limit))
        followups = [describe_demo_follow_up(row) for row in followups]
        followup_summary = _one(cur, """SELECT count(*) AS open_count,
            count(*) FILTER (WHERE due_at<CURRENT_TIMESTAMP) AS overdue_count
            FROM public.follow_up WHERE patient_id=%s AND status='OPEN'""", (patient_id,))
        recent = _all(cur, """SELECT vr.reading_id,vr.vital_type_id,vt.vital_name,vt.canonical_unit,
            vr.numeric_value,vr.raw_value,bp.systolic,bp.diastolic,vr.recorded_at,vr.source,vr.quality_status,
            sa.total_steps,ss.duration_minutes
            FROM public.vital_reading vr JOIN public.vital_type vt USING(vital_type_id)
            LEFT JOIN public.blood_pressure_detail bp USING(reading_id)
            LEFT JOIN public.step_aggregate sa USING(reading_id)
            LEFT JOIN public.sleep_session ss USING(reading_id)
            WHERE vr.patient_id=%s ORDER BY vr.recorded_at DESC,vr.reading_id DESC LIMIT %s""", (patient_id, limit))
        notifications = _notifications(cur, 'patient', patient_id, limit)
        return {'patient':patient, 'latest_vitals':latest, 'monitoring_plan':plan,
                'monitoring_schedules':schedules, 'next_scheduled_reading':next_reading,
                'adherence':adherence, 'devices':devices,
                'device_summary':{'total':len(devices),'connected':sum(d['current_status']=='CONNECTED' for d in devices)},
                'recent_alerts':alerts, 'open_followups':followups, 'followup_summary':followup_summary,
                'recent_readings':recent,
                'notifications':notifications}


# Sort consistently with the clinical alerts endpoint. Older alerts of the same
# severity are shown first; the ID breaks ties deterministically.
_ALERT_ORDER = "CASE a.severity WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 3 ELSE 4 END, a.triggered_at, a.alert_id"


_TREND_WINDOWS = {'24h': timedelta(days=1), '7d': timedelta(days=7), '30d': timedelta(days=30)}
_TREND_VITALS = {'spo2': 3, 'blood_pressure': 1}


def _monitoring_trends(cur, clinician_id, patient_id, window):
    patients = _all(cur, """SELECT patient_id, first_name || ' ' || last_name AS patient_name
        FROM public.patient WHERE clinician_id=%s ORDER BY lower(first_name || ' ' || last_name), patient_id""", (clinician_id,))
    assigned = {patient['patient_id']: patient for patient in patients}
    explicit = patient_id is not None
    if explicit and patient_id not in assigned:
        raise HTTPException(404, 'Assigned patient not found')
    trends = dict.fromkeys(_TREND_VITALS)
    if not assigned:
        return patients, None, trends

    end = _one(cur, 'SELECT CURRENT_TIMESTAMP AS end_at')['end_at']
    start = end - _TREND_WINDOWS[window]
    if not explicit:
        # Probe the patient history index for each vital within the window.
        preferred = _one(cur, """SELECT p.patient_id
            FROM public.patient p CROSS JOIN (VALUES (1), (3)) AS vt(vital_type_id)
            JOIN LATERAL (
                SELECT v.recorded_at FROM public.vital_reading v
                WHERE v.patient_id=p.patient_id AND v.vital_type_id=vt.vital_type_id
                  AND v.quality_status='VALID' AND v.recorded_at BETWEEN %s AND %s
                ORDER BY v.recorded_at DESC, v.reading_id DESC LIMIT 1
            ) recent ON TRUE
            WHERE p.clinician_id=%s
            GROUP BY p.patient_id
            ORDER BY count(*) DESC, max(recent.recorded_at) DESC, p.patient_id LIMIT 1""",
            (start, end, clinician_id))
        patient_id = preferred['patient_id'] if preferred else patients[0]['patient_id']

    rules = _all(cur, """SELECT vital_type_id, rule_id, rule_type, measured_component, low_limit, high_limit
        FROM (
            SELECT r.*, count(*) OVER (PARTITION BY r.vital_type_id, r.measured_component) AS matches
            FROM public.monitoring_plan m JOIN public.alert_rule r USING (plan_id)
            WHERE m.patient_id=%s AND m.status='ACTIVE' AND m.start_date<=CURRENT_DATE
              AND (m.end_date IS NULL OR m.end_date>=CURRENT_DATE)
              AND r.vital_type_id IN (1,3) AND r.enabled AND r.rule_type='THRESHOLD'
              AND r.context_type IS NULL
        ) configured WHERE matches=1 ORDER BY vital_type_id, measured_component""", (patient_id,))
    series = _all(cur, """SELECT vt.vital_type_id, vt.vital_name, vt.canonical_unit,
               point.reading_id, point.recorded_at, point.numeric_value, b.systolic, b.diastolic
        FROM public.vital_type vt
        LEFT JOIN LATERAL (
            SELECT v.reading_id, v.recorded_at, v.numeric_value
            FROM public.vital_reading v
            WHERE v.patient_id=%s AND v.vital_type_id=vt.vital_type_id
              AND v.quality_status='VALID' AND v.recorded_at BETWEEN %s AND %s
            ORDER BY v.recorded_at DESC, v.reading_id DESC LIMIT 201
        ) point ON TRUE
        LEFT JOIN public.blood_pressure_detail b ON b.reading_id=point.reading_id
        WHERE vt.vital_type_id IN (1,3)
        ORDER BY vt.vital_type_id, point.recorded_at DESC, point.reading_id DESC""", (patient_id, start, end))
    for key, vital in _TREND_VITALS.items():
        rows = [row for row in series if row['vital_type_id'] == vital]
        points = [{field: row[field] for field in ('reading_id', 'recorded_at', 'numeric_value', 'systolic', 'diastolic')}
                  for row in rows if row['reading_id'] is not None]
        latest = points[0] if points else _one(cur, """SELECT reading_id, recorded_at
            FROM public.vital_reading WHERE patient_id=%s AND vital_type_id=%s
              AND quality_status='VALID' AND recorded_at<%s
            ORDER BY recorded_at DESC, reading_id DESC LIMIT 1""", (patient_id, vital, start))
        thresholds = [{field: rule[field] for field in
                       ('rule_id', 'rule_type', 'measured_component', 'low_limit', 'high_limit')}
                      for rule in rules if rule['vital_type_id'] == vital]
        legacy_threshold = thresholds[0] if len(thresholds) == 1 else dict.fromkeys(
            ('rule_id', 'rule_type', 'measured_component', 'low_limit', 'high_limit'))
        trends[key] = {
            **assigned[patient_id], **legacy_threshold,
            **{field: rows[0][field] for field in ('vital_type_id', 'vital_name', 'canonical_unit')},
            'alert_id': None,
            'selection': 'SELECTED_PATIENT' if explicit else 'LATEST_ASSIGNED_READING',
            'anchor_reading_id': latest['reading_id'] if latest else None,
            'anchor_at': latest['recorded_at'] if latest else None,
            'last_reading_at': latest['recorded_at'] if latest else None,
            'from_at': start, 'to_at': end,
            'thresholds': thresholds,
            'thresholds_are_current_rule_config': bool(thresholds),
            'truncated': len(points) > 200, 'readings': list(reversed(points[:200])),
        }
    return patients, patient_id, trends


@router.get('/clinicians/me/dashboard', tags=['Clinician Dashboard'])
def get_clinician_dashboard(
    adherence_from: date | None = Query(default=None),
    adherence_to: date | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
    clinician_id: int = Depends(get_current_clinician),
    trend_patient_id: int | None = Query(default=None, ge=1, le=9223372036854775807),
    trend_window: Literal['24h', '7d', '30d'] = Query(default='7d'),
):
    """Read-only clinician overview, scoped to currently assigned patients.

    Adherence is occurrence-weighted across the selected inclusive UTC date range.
    Historical occurrences are retained regardless of current plan status.
    """
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _context(cur, 'clinician', clinician_id)
        start,end=_window(cur,adherence_from,adherence_to)
        clinician = _one(cur, """SELECT clinician_id,first_name,last_name,email,specialty
            FROM public.clinician WHERE clinician_id=%s""", (clinician_id,))
        if clinician is None:
            raise HTTPException(404, 'Clinician profile not found')
        trend_patients, selected_patient, trends = _monitoring_trends(
            cur, clinician_id, trend_patient_id, trend_window,
        )
        summary = _one(cur, """SELECT count(*) AS total_patients,
            count(*) FILTER (WHERE EXISTS (SELECT 1 FROM public.monitoring_plan m
                WHERE m.patient_id=p.patient_id AND m.status='ACTIVE' AND m.start_date<=CURRENT_DATE
                  AND (m.end_date IS NULL OR m.end_date>=CURRENT_DATE))) AS patients_with_current_plan
            FROM public.patient p WHERE p.clinician_id=%s""", (clinician_id,))
        alert_counts = _one(cur, """SELECT
            count(*) FILTER (WHERE a.severity='CRITICAL') AS critical_alerts,
            count(*) FILTER (WHERE a.status='NEW') AS new_alerts
            FROM public.alert a JOIN public.patient p USING(patient_id)
            WHERE p.clinician_id=%s AND a.status<>'RESOLVED'""", (clinician_id,))
        followup_counts = _one(cur, """SELECT count(*) FILTER (WHERE f.due_at<CURRENT_TIMESTAMP) AS overdue_followups,
            count(*) FILTER (WHERE f.due_at::date=CURRENT_DATE) AS followups_due_today
            FROM public.follow_up f JOIN public.patient p USING(patient_id)
            WHERE p.clinician_id=%s AND f.status='OPEN'""", (clinician_id,))
        summary.update(critical_alerts=alert_counts['critical_alerts'],overdue_followups=followup_counts['overdue_followups'])
        unread=_one(cur,"""SELECT count(*) AS unread_notifications FROM public.notification
            WHERE recipient_clinician_id=%s AND status='SENT'""",(clinician_id,))
        actions={'alerts_awaiting_acknowledgement':alert_counts['new_alerts'],**followup_counts,**unread}
        priority = _all(cur, f"""SELECT a.alert_id,a.patient_id,p.first_name||' '||p.last_name AS patient_name,
            a.vital_type_id,vt.vital_name,vt.canonical_unit,a.severity,a.status,a.triggered_at,a.last_triggered_at,
            r.rule_type,r.measured_component,r.low_limit,r.high_limit,
            e.evidence_id,e.reading_id,e.evidence_type,e.observed_value,e.evaluated_at,
            COALESCE(e.evidence_type,r.rule_type) AS reason_type
            FROM public.alert a JOIN public.patient p ON p.patient_id=a.patient_id
            JOIN public.vital_type vt ON vt.vital_type_id=a.vital_type_id
            LEFT JOIN LATERAL (SELECT evidence_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at
                FROM public.alert_evidence WHERE alert_id=a.alert_id
                ORDER BY evaluated_at DESC,evidence_id DESC LIMIT 1) e ON TRUE
            JOIN public.alert_rule r ON r.rule_id=COALESCE(e.rule_id,a.primary_rule_id)
            WHERE p.clinician_id=%s AND a.status<>'RESOLVED'
            ORDER BY {_ALERT_ORDER} LIMIT %s""", (clinician_id,limit))
        adherence = calculate_monitoring_adherence(
            cur, start, end, clinician_id=clinician_id
        )
        return {'clinician':clinician,'summary':summary,'priority_attention':priority,
                'todays_actions':actions,'monitoring_trends':trends,
                'trend_patients':trend_patients,'trend_patient_id':selected_patient,'trend_window':trend_window,
                'monitoring_adherence':adherence}
