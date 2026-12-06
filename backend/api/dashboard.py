"""Phase 5 read-only patient and clinician dashboard summaries.

Existing JWT dependencies, API database login and RLS are retained.
No worker or schema changes. Dates and reporting windows use UTC.
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.auth.security import get_current_patient, get_current_clinician
from backend.db.connection import get_api_connection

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
                 WHEN start_date>CURRENT_DATE THEN 'NOT_STARTED'
                 WHEN end_date<CURRENT_DATE THEN 'EXPIRED'
                 ELSE 'ACTIVE' END AS effective_status
            FROM public.monitoring_plan WHERE patient_id=%s
            ORDER BY (status='ACTIVE') DESC,start_date DESC,plan_id DESC LIMIT 1""", (patient_id,))
        schedules, next_reading = [], None
        if plan and plan['effective_status'] == 'ACTIVE':
            schedules = _all(cur, """SELECT s.schedule_id,s.vital_type_id,vt.vital_name,
                vt.canonical_unit,s.frequency_type,s.scheduled_time,s.days_of_week,
                s.interval_minutes,s.grace_period_minutes,s.expected_source,s.device_id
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
                  AND o.due_at::date>=p.start_date
                  AND (p.end_date IS NULL OR o.due_at::date<=p.end_date)
                ORDER BY o.due_at,o.occurrence_id LIMIT 1""", (patient_id, plan['plan_id']))

        # Historical adherence is independent of the current stored plan status.
        counts = _one(cur, """SELECT count(o.occurrence_id) FILTER (WHERE o.status='COMPLETED') AS completed,
            count(o.occurrence_id) FILTER (WHERE o.status='MISSED') AS missed,
            count(o.occurrence_id) FILTER (WHERE o.status='PENDING') AS pending_due
            FROM public.scheduled_reading_occurrence o
            JOIN public.monitoring_schedule s USING(schedule_id)
            JOIN public.monitoring_plan p USING(plan_id)
            WHERE p.patient_id=%s AND o.due_at>=%s::date
              AND o.due_at<(%s::date+1) AND o.due_at<=CURRENT_TIMESTAMP""", (patient_id, start, end))
        evaluated = counts['completed'] + counts['missed']
        adherence = {'from_date': start, 'to_date': end, **counts, 'evaluated': evaluated,
                     'percentage': round(100*counts['completed']/evaluated, 2) if evaluated else None}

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


def _trend(cur, clinician_id, vital_type_id, window):
    """Alert-linked valid readings; otherwise latest assigned-patient series.

    Anchor to a real recorded timestamp (not today's date for historical demo data).
    BP returns both components; a rule threshold applies only to its named component.
    Current rule limits are configuration, not a reconstructed historical snapshot.
    """
    anchor = _one(cur, f"""SELECT a.alert_id,a.patient_id,
        p.first_name||' '||p.last_name AS patient_name,
        v.reading_id AS anchor_reading_id,v.recorded_at AS anchor_at,
        r.rule_id,r.rule_type,r.measured_component,r.low_limit,r.high_limit
        FROM public.alert a JOIN public.patient p ON p.patient_id=a.patient_id
        JOIN LATERAL (
            SELECT e.rule_id,vr.reading_id,vr.recorded_at
            FROM public.alert_evidence e JOIN public.vital_reading vr ON vr.reading_id=e.reading_id
            WHERE e.alert_id=a.alert_id AND vr.patient_id=a.patient_id
              AND vr.vital_type_id=a.vital_type_id AND vr.quality_status='VALID'
              AND vr.recorded_at<=CURRENT_TIMESTAMP
            ORDER BY e.evaluated_at DESC,e.evidence_id DESC LIMIT 1
        ) v ON TRUE
        JOIN public.alert_rule r ON r.rule_id=v.rule_id
        WHERE p.clinician_id=%s AND a.vital_type_id=%s AND a.status<>'RESOLVED'
        ORDER BY {_ALERT_ORDER} LIMIT 1""", (clinician_id,vital_type_id))
    selection = 'ALERT_EVIDENCE'
    if anchor is None:
        selection = 'LATEST_ASSIGNED_READING'
        anchor = _one(cur, """SELECT p.patient_id,p.first_name||' '||p.last_name AS patient_name,
            v.reading_id AS anchor_reading_id,v.recorded_at AS anchor_at
            FROM public.patient p JOIN LATERAL (
                SELECT reading_id,recorded_at FROM public.vital_reading
                WHERE patient_id=p.patient_id AND vital_type_id=%s AND quality_status='VALID'
                  AND recorded_at<=CURRENT_TIMESTAMP
                ORDER BY recorded_at DESC,reading_id DESC LIMIT 1
            ) v ON TRUE WHERE p.clinician_id=%s
            ORDER BY v.recorded_at DESC,v.reading_id DESC LIMIT 1""", (vital_type_id,clinician_id))
        if anchor is None:
            return None
        anchor.update(alert_id=None,rule_id=None,rule_type=None,measured_component=None,low_limit=None,high_limit=None)
    end=anchor['anchor_at']
    start=end-window
    catalog=_one(cur, 'SELECT vital_type_id,vital_name,canonical_unit FROM public.vital_type WHERE vital_type_id=%s', (vital_type_id,))
    points=_all(cur, """SELECT v.reading_id,v.recorded_at,v.numeric_value,b.systolic,b.diastolic
        FROM public.vital_reading v LEFT JOIN public.blood_pressure_detail b ON b.reading_id=v.reading_id
        WHERE v.patient_id=%s AND v.vital_type_id=%s AND v.quality_status='VALID'
          AND v.recorded_at BETWEEN %s AND %s
        ORDER BY v.recorded_at DESC,v.reading_id DESC LIMIT 201""", (anchor['patient_id'],vital_type_id,start,end))
    return {**anchor,**catalog,'selection':selection,'from_at':start,'to_at':end,
            'thresholds_are_current_rule_config':anchor['rule_id'] is not None,
            'truncated':len(points)>200,'readings':list(reversed(points[:200]))}


@router.get('/clinicians/me/dashboard', tags=['Clinician Dashboard'])
def get_clinician_dashboard(
    adherence_from: date | None = Query(default=None),
    adherence_to: date | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
    clinician_id: int = Depends(get_current_clinician),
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
        counts=_one(cur,"""SELECT count(o.occurrence_id) FILTER (WHERE o.status='COMPLETED') AS completed,
            count(o.occurrence_id) FILTER (WHERE o.status='MISSED') AS missed,
            count(o.occurrence_id) FILTER (WHERE o.status='PENDING') AS pending_due
            FROM public.scheduled_reading_occurrence o
            JOIN public.monitoring_schedule s USING(schedule_id)
            JOIN public.monitoring_plan m USING(plan_id)
            JOIN public.patient p ON p.patient_id=m.patient_id
            WHERE p.clinician_id=%s AND o.due_at>=%s::date
              AND o.due_at<(%s::date+1) AND o.due_at<=CURRENT_TIMESTAMP""",(clinician_id,start,end))
        evaluated=counts['completed']+counts['missed']
        adherence={'from_date':start,'to_date':end,**counts,'evaluated':evaluated,
                   'percentage':round(100*counts['completed']/evaluated,2) if evaluated else None}
        return {'clinician':clinician,'summary':summary,'priority_attention':priority,
                'todays_actions':actions,'monitoring_trends':{
                    'spo2':_trend(cur,clinician_id,3,timedelta(hours=6)),
                    'blood_pressure':_trend(cur,clinician_id,1,timedelta(days=7))},
                'monitoring_adherence':adherence}
