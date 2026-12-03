from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg.types.json import Jsonb

from backend.auth.security import get_current_clinician, get_current_patient
from backend.auth.clinical_security import get_current_actor
from backend.db.connection import get_api_connection
from backend.schemas.clinical import (
    AlertStatusChange, ClinicalReviewCreate, ClinicalNoteCreate,
    FollowUpCreate, FollowUpUpdate,
)

router = APIRouter(tags=['Clinical Workflows'])


def _clinician_context(cur, clinician_id: int) -> None:
    cur.execute('SET LOCAL ROLE vitanex_clinician')
    cur.execute("SELECT set_config('app.clinician_id', %s, true)", (str(clinician_id),))
    cur.execute("SELECT set_config('app.patient_id', '', true)")


def _patient_context(cur, patient_id: int) -> None:
    cur.execute('SET LOCAL ROLE vitanex_patient')
    cur.execute("SELECT set_config('app.patient_id', %s, true)", (str(patient_id),))
    cur.execute("SELECT set_config('app.clinician_id', '', true)")


@router.get('/alerts')
def list_alerts(
    alert_status: str | None = Query(default=None, alias='status', pattern='^(NEW|ACKNOWLEDGED|IN_REVIEW|RESOLVED)$'),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    """Assigned-patient alerts. Defaults to unresolved alerts, most severe first."""
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute(
            """SELECT a.alert_id, a.patient_id, p.first_name || ' ' || p.last_name AS patient_name,
                      a.vital_type_id, vt.vital_name, a.severity, a.status,
                      a.triggered_at, a.last_triggered_at, a.acknowledged_at
               FROM alert a JOIN patient p ON p.patient_id=a.patient_id
               JOIN vital_type vt ON vt.vital_type_id=a.vital_type_id
               WHERE (%s::text IS NOT NULL AND a.status=%s)
                    OR (%s::text IS NULL AND a.status <> 'RESOLVED')
               ORDER BY CASE a.severity WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2
                         WHEN 'MEDIUM' THEN 3 ELSE 4 END, a.triggered_at ASC
               LIMIT %s OFFSET %s""",
            (alert_status, alert_status, alert_status, limit, offset),
        )
        return cur.fetchall()


@router.get('/alerts/{alert_id}')
def get_alert_detail(alert_id: int, clinician_id: int = Depends(get_current_clinician)):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute(
            """SELECT a.*, p.first_name || ' ' || p.last_name AS patient_name,
                      vt.vital_name, r.rule_type, r.measured_component,
                      r.low_limit, r.high_limit, r.rule_parameters
               FROM alert a JOIN patient p ON p.patient_id=a.patient_id
               JOIN vital_type vt ON vt.vital_type_id=a.vital_type_id
               JOIN alert_rule r ON r.rule_id=a.primary_rule_id
               WHERE a.alert_id=%s""", (alert_id,)
        )
        alert = cur.fetchone()
        if alert is None:
            raise HTTPException(404, 'Alert not found')
        cur.execute(
            """SELECT e.evidence_id, e.reading_id, e.rule_id, e.evidence_type,
                      e.observed_value, e.baseline_value, e.deviation_value,
                      e.evidence_details, e.evaluated_at, vr.recorded_at,
                      vr.numeric_value, vr.raw_value, bp.systolic, bp.diastolic
               FROM alert_evidence e LEFT JOIN vital_reading vr ON vr.reading_id=e.reading_id
               LEFT JOIN blood_pressure_detail bp ON bp.reading_id=e.reading_id
               WHERE e.alert_id=%s ORDER BY e.evaluated_at DESC""", (alert_id,)
        )
        evidence = cur.fetchall()
        cur.execute(
            """SELECT history_id, previous_status, new_status, changed_at,
                      changed_by_actor_type, changed_by_clinician_id, change_reason
               FROM alert_status_history WHERE alert_id=%s ORDER BY changed_at, history_id""", (alert_id,)
        )
        history = cur.fetchall()
        cur.execute(
            """SELECT review_id, clinician_id, reviewed_at, review_outcome, review_summary
               FROM clinical_review WHERE alert_id=%s ORDER BY reviewed_at DESC""", (alert_id,)
        )
        reviews = cur.fetchall()
        return {'alert': alert, 'evidence': evidence, 'status_history': history, 'reviews': reviews}


@router.post('/alerts/{alert_id}/status', status_code=201)
def change_alert_status(
    alert_id: int, body: AlertStatusChange,
    clinician_id: int = Depends(get_current_clinician),
):
    """Write the history row; the existing database trigger updates alert.status."""
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute('SELECT status, triggered_at FROM alert WHERE alert_id=%s', (alert_id,))
        alert = cur.fetchone()
        if alert is None:
            raise HTTPException(404, 'Alert not found')
        transitions = {'NEW': 'ACKNOWLEDGED', 'ACKNOWLEDGED': 'IN_REVIEW', 'IN_REVIEW': 'RESOLVED'}
        expected = transitions.get(alert['status'])
        if body.new_status != expected:
            raise HTTPException(409, f"Invalid transition from {alert['status']}; next status must be {expected or 'none'}")
        cur.execute(
            """INSERT INTO alert_status_history
               (alert_id, previous_status, new_status, changed_at,
                changed_by_actor_type, changed_by_clinician_id, change_reason)
               VALUES (%s,%s,%s,%s,'CLINICIAN',%s,%s) RETURNING history_id""",
            (alert_id, alert['status'], body.new_status, datetime.now(timezone.utc), clinician_id, body.change_reason),
        )
        return {'history_id': cur.fetchone()['history_id'], 'alert_id': alert_id, 'status': body.new_status}


@router.post('/alerts/{alert_id}/reviews', status_code=201)
def create_review(alert_id: int, body: ClinicalReviewCreate, clinician_id: int = Depends(get_current_clinician)):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute('SELECT status FROM alert WHERE alert_id=%s', (alert_id,))
        alert = cur.fetchone()
        if alert is None:
            raise HTTPException(404, 'Alert not found')
        if alert['status'] == 'NEW':
            raise HTTPException(409, 'Acknowledge the alert before recording a review')
        cur.execute(
            """INSERT INTO clinical_review(alert_id, clinician_id, reviewed_at, review_outcome, review_summary)
               VALUES (%s,%s,%s,%s,%s) RETURNING review_id, reviewed_at""",
            (alert_id, clinician_id, datetime.now(timezone.utc), body.review_outcome, body.review_summary),
        )
        review = cur.fetchone()
        if alert['status'] == 'ACKNOWLEDGED':
            cur.execute(
                """INSERT INTO alert_status_history
                   (alert_id, previous_status, new_status, changed_at, changed_by_actor_type,
                    changed_by_clinician_id, change_reason)
                   VALUES (%s,'ACKNOWLEDGED','IN_REVIEW',%s,'CLINICIAN',%s,'Clinical review recorded')""",
                (alert_id, review['reviewed_at'], clinician_id),
            )
        return {'review_id': review['review_id'], 'alert_id': alert_id, 'reviewed_at': review['reviewed_at']}


@router.post('/patients/{patient_id}/notes', status_code=201)
def create_clinical_note(patient_id: int, body: ClinicalNoteCreate, clinician_id: int = Depends(get_current_clinician)):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute(
            """INSERT INTO clinical_note(patient_id, clinician_id, review_id, note_type, note_text, note_details)
               VALUES (%s,%s,%s,%s,%s,%s) RETURNING note_id, created_at""",
            (patient_id, clinician_id, body.review_id, body.note_type, body.note_text,
             Jsonb(body.note_details) if body.note_details is not None else None),
        )
        note = cur.fetchone()
        return {'note_id': note['note_id'], 'patient_id': patient_id, 'created_at': note['created_at']}


@router.get('/follow-ups')
def list_follow_ups(
    patient_id: int | None = None,
    followup_status: str | None = Query(default=None, alias='status', pattern='^(OPEN|COMPLETED|CANCELLED)$'),
    overdue_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute(
            """SELECT f.*, p.first_name || ' ' || p.last_name AS patient_name
               FROM follow_up f JOIN patient p ON p.patient_id=f.patient_id
               WHERE (%s::bigint IS NULL OR f.patient_id=%s)
                 AND (%s::text IS NULL OR f.status=%s)
                 AND (NOT %s OR (f.status='OPEN' AND f.due_at < now()))
               ORDER BY f.due_at ASC LIMIT %s OFFSET %s""",
            (patient_id, patient_id, followup_status, followup_status, overdue_only, limit, offset),
        )
        return cur.fetchall()


@router.post('/follow-ups', status_code=201)
def create_follow_up(body: FollowUpCreate, clinician_id: int = Depends(get_current_clinician)):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute(
            """INSERT INTO follow_up(patient_id, clinician_id, review_id, followup_type, description, due_at)
               VALUES (%s,%s,%s,%s,%s,%s) RETURNING followup_id, assigned_at, due_at, status""",
            (body.patient_id, clinician_id, body.review_id, body.followup_type, body.description, body.due_at),
        )
        return cur.fetchone()


@router.patch('/follow-ups/{followup_id}')
def update_follow_up(followup_id: int, body: FollowUpUpdate, clinician_id: int = Depends(get_current_clinician)):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, 'At least one field must be provided')
    allowed = {'status', 'due_at', 'description'}
    if set(changes) - allowed:
        raise HTTPException(422, 'Unsupported follow-up field')
    assignments, values = [], []
    for key, value in changes.items():
        assignments.append(f'{key}=%s')
        values.append(value)
    if changes.get('status') == 'COMPLETED':
        assignments.append('completed_at=now()')
    elif changes.get('status') in ('OPEN', 'CANCELLED'):
        assignments.append('completed_at=NULL')
    values.append(followup_id)
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute(
            f"UPDATE follow_up SET {', '.join(assignments)} WHERE followup_id=%s RETURNING followup_id, status, due_at, completed_at, description",
            values,
        )
        row = cur.fetchone()
        if row is None:
            raise HTTPException(404, 'Follow-up not found')
        return row


@router.get('/my/alerts')
def patient_alerts(patient_id: int = Depends(get_current_patient)):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _patient_context(cur, patient_id)
        cur.execute(
            """SELECT alert_id, vital_type_id, severity, status, triggered_at,
                      last_triggered_at, acknowledged_at, resolved_at
               FROM alert WHERE patient_id=%s ORDER BY triggered_at DESC LIMIT 100""", (patient_id,)
        )
        return cur.fetchall()


@router.get('/my/follow-ups')
def patient_follow_ups(patient_id: int = Depends(get_current_patient)):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _patient_context(cur, patient_id)
        cur.execute(
            """SELECT followup_id, followup_type, description, assigned_at, due_at, status, completed_at
               FROM follow_up WHERE patient_id=%s ORDER BY due_at DESC LIMIT 100""", (patient_id,)
        )
        return cur.fetchall()


@router.get('/notifications')
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor: dict = Depends(get_current_actor),
):
    """Return delivered notifications for the authenticated recipient."""

    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:

        if actor['role'] == 'CLINICIAN':
            _clinician_context(cur, actor['clinician_id'])

            cur.execute(
                """SELECT n.notification_id,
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
                   WHERE n.recipient_clinician_id = %s
                     AND n.status IN ('SENT', 'READ')
                     AND (NOT %s OR n.status = 'SENT')
                   ORDER BY n.sent_at DESC NULLS LAST,
                            n.notification_id DESC
                   LIMIT %s OFFSET %s""",
                (
                    actor['clinician_id'],
                    unread_only,
                    limit,
                    offset,
                ),
            )

        else:
            _patient_context(cur, actor['patient_id'])

            cur.execute(
                """SELECT notification_id,
                          notification_type,
                          priority,
                          title,
                          message,
                          status,
                          created_at,
                          sent_at,
                          read_at
                   FROM notification
                   WHERE recipient_patient_id = %s
                     AND status IN ('SENT', 'READ')
                     AND (NOT %s OR status = 'SENT')
                   ORDER BY sent_at DESC NULLS LAST,
                            notification_id DESC
                   LIMIT %s OFFSET %s""",
                (
                    actor['patient_id'],
                    unread_only,
                    limit,
                    offset,
                ),
            )

        return cur.fetchall()


@router.get('/my/notifications')
def patient_notifications(
    unread_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    patient_id: int = Depends(get_current_patient),
):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:

        _patient_context(cur, patient_id)

        cur.execute(
            """SELECT notification_id,
                      notification_type,
                      priority,
                      title,
                      message,
                      status,
                      created_at,
                      sent_at,
                      read_at
               FROM notification
               WHERE recipient_patient_id = %s
                 AND status IN ('SENT', 'READ')
                 AND (NOT %s OR status = 'SENT')
               ORDER BY sent_at DESC NULLS LAST,
                        notification_id DESC
               LIMIT %s""",
            (patient_id, unread_only, limit),
        )

        return cur.fetchall()


def _mark_recipient_notification_read(
    cur,
    notification_id: int,
    role: str,
    identity: int,
):
    recipient = {
        'CLINICIAN': 'recipient_clinician_id',
        'PATIENT': 'recipient_patient_id',
    }[role]

    cur.execute(
        f"""UPDATE notification
            SET status = 'READ',
                read_at = now()
            WHERE notification_id = %s
              AND {recipient} = %s
              AND status = 'SENT'
            RETURNING notification_id, status, read_at""",
        (notification_id, identity),
    )

    row = cur.fetchone()

    if row is None:
        cur.execute(
            f"""SELECT notification_id, status, read_at
                FROM notification
                WHERE notification_id = %s
                  AND {recipient} = %s
                  AND status = 'READ'""",
            (notification_id, identity),
        )

        row = cur.fetchone()

    if row is None:
        raise HTTPException(
            404,
            'Sent notification not found for this recipient',
        )

    return row

@router.patch('/notifications/{notification_id}/read')
def mark_notification_read(
    notification_id: int,
    actor: dict = Depends(get_current_actor),
):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:

        if actor['role'] == 'CLINICIAN':
            _clinician_context(cur, actor['clinician_id'])

            return _mark_recipient_notification_read(
                cur,
                notification_id,
                'CLINICIAN',
                actor['clinician_id'],
            )

        _patient_context(cur, actor['patient_id'])

        return _mark_recipient_notification_read(
            cur,
            notification_id,
            'PATIENT',
            actor['patient_id'],
        )


@router.patch('/my/notifications/{notification_id}/read')
def mark_patient_notification_read(
    notification_id: int,
    patient_id: int = Depends(get_current_patient),
):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:

        _patient_context(cur, patient_id)

        return _mark_recipient_notification_read(
            cur,
            notification_id,
            'PATIENT',
            patient_id,
        )
