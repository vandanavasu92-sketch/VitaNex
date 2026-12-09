from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg.types.json import Jsonb
from psycopg.errors import (
    CheckViolation,
    ForeignKeyViolation,
    UniqueViolation,
    RaiseException,
    NumericValueOutOfRange,
)
from pydantic import ValidationError

from backend.auth.security import get_current_clinician, get_current_patient
from backend.auth.clinical_security import get_current_actor
from backend.db.connection import get_api_connection
from backend.services.patient_messages import describe_demo_follow_up, fetch_notifications, fetch_patient_notifications
from backend.schemas.clinical import (
    AlertStatusChange, ClinicalReviewCreate, ClinicalNoteCreate,
    AlertRuleCreate,
    AlertRuleUpdate,
    AlertRuleType,
    AlertRuleSeverity,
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
    alert_status: str | None = Query(
        default=None,
        alias='status',
        pattern='^(NEW|ACKNOWLEDGED|IN_REVIEW|RESOLVED)$',
    ),
    patient_id: int | None = Query(default=None, ge=1),
    include_resolved: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    """Return assigned-patient alerts with optional history filters."""

    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)

        if patient_id is not None:
            cur.execute(
                """SELECT patient_id
                   FROM public.patient
                   WHERE patient_id = %s
                     AND clinician_id = %s""",
                (patient_id, clinician_id),
            )

            if cur.fetchone() is None:
                raise HTTPException(404, 'Patient not found')

        cur.execute(
            """SELECT
                   a.alert_id,
                   a.patient_id,
                   p.first_name || ' ' || p.last_name AS patient_name,
                   a.vital_type_id,
                   vt.vital_name,
                   a.severity,
                   a.status,
                   a.triggered_at,
                   a.last_triggered_at,
                   a.acknowledged_at,
                   a.resolved_at
               FROM public.alert a
               JOIN public.patient p
                   ON p.patient_id = a.patient_id
               JOIN public.vital_type vt
                   ON vt.vital_type_id = a.vital_type_id
               WHERE p.clinician_id = %s
                 AND (%s::bigint IS NULL OR a.patient_id = %s)
                 AND (
                     (%s::text IS NOT NULL AND a.status = %s)
                     OR
                     (%s::text IS NULL
                      AND (%s OR a.status <> 'RESOLVED'))
                 )
               ORDER BY
                   CASE a.severity
                       WHEN 'CRITICAL' THEN 1
                       WHEN 'HIGH' THEN 2
                       WHEN 'MEDIUM' THEN 3
                       ELSE 4
                   END,
                   a.triggered_at ASC,
                   a.alert_id ASC
               LIMIT %s OFFSET %s""",
            (
                clinician_id,
                patient_id,
                patient_id,
                alert_status,
                alert_status,
                alert_status,
                include_resolved,
                limit,
                offset,
            ),
        )

        return cur.fetchall()

@router.get('/alert-rules')
def list_alert_rules(
    patient_id: int | None = Query(default=None, ge=1),
    plan_id: int | None = Query(default=None, ge=1),
    vital_type_id: int | None = Query(
        default=None, ge=1, le=7
    ),
    rule_type: AlertRuleType | None = None,
    severity: AlertRuleSeverity | None = None,
    enabled: bool | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    """Retrieve alert rules for currently assigned patients."""

    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)

        if patient_id is not None:
            cur.execute(
                """SELECT patient_id
                   FROM public.patient
                   WHERE patient_id = %s
                     AND clinician_id = %s""",
                (patient_id, clinician_id),
            )

            if cur.fetchone() is None:
                raise HTTPException(404, 'Patient not found')

        if plan_id is not None:
            cur.execute(
                """SELECT mp.plan_id
                   FROM public.monitoring_plan mp
                   JOIN public.patient p
                       ON p.patient_id = mp.patient_id
                   WHERE mp.plan_id = %s
                     AND p.clinician_id = %s
                     AND (%s::bigint IS NULL
                          OR mp.patient_id = %s)""",
                (
                    plan_id,
                    clinician_id,
                    patient_id,
                    patient_id,
                ),
            )

            if cur.fetchone() is None:
                raise HTTPException(
                    404, 'Monitoring plan not found'
                )

        cur.execute(
            """SELECT
                   r.rule_id,
                   r.plan_id,
                   mp.patient_id,
                   p.first_name || ' ' || p.last_name
                       AS patient_name,
                   mp.plan_name,
                   mp.status AS plan_status,
                   r.vital_type_id,
                   vt.vital_name,
                   vt.canonical_unit,
                   r.rule_type,
                   r.measured_component,
                   r.context_type,
                   r.context_value,
                   r.low_limit,
                   r.high_limit,
                   r.rule_parameters,
                   r.severity,
                   r.evaluation_window,
                   r.escalation_delay_minutes,
                   r.enabled,
                   r.created_at
               FROM public.alert_rule r
               JOIN public.monitoring_plan mp
                   ON mp.plan_id = r.plan_id
               JOIN public.patient p
                   ON p.patient_id = mp.patient_id
               JOIN public.vital_type vt
                   ON vt.vital_type_id = r.vital_type_id
               WHERE p.clinician_id = %s
                 AND (%s::bigint IS NULL
                      OR mp.patient_id = %s)
                 AND (%s::bigint IS NULL
                      OR r.plan_id = %s)
                 AND (%s::smallint IS NULL
                      OR r.vital_type_id = %s)
                 AND (%s::text IS NULL
                      OR r.rule_type = %s)
                 AND (%s::text IS NULL
                      OR r.severity = %s)
                 AND (%s::boolean IS NULL
                      OR r.enabled = %s)
               ORDER BY
                   mp.patient_id ASC,
                   r.vital_type_id ASC,
                   r.rule_id ASC
               LIMIT %s OFFSET %s""",
            (
                clinician_id,
                patient_id,
                patient_id,
                plan_id,
                plan_id,
                vital_type_id,
                vital_type_id,
                rule_type,
                rule_type,
                severity,
                severity,
                enabled,
                enabled,
                limit,
                offset,
            ),
        )

        return cur.fetchall()

def _validate_alert_rule_context(cur, rule):
    """Reuse the database measurement context validator."""

    if rule.context_type is None:
        return

    cur.execute(
        """SELECT public.vitanex_is_valid_context(
                   %s::smallint,
                   %s::varchar,
                   %s::varchar
               ) AS valid_context""",
        (
            rule.vital_type_id,
            rule.context_type,
            rule.context_value,
        ),
    )

    result = cur.fetchone()

    if result is None or result['valid_context'] is not True:
        raise HTTPException(
            422,
            'Invalid measurement context for the selected vital type',
        )


@router.post('/alert-rules', status_code=201)
def create_alert_rule(
    body: AlertRuleCreate,
    clinician_id: int = Depends(get_current_clinician),
):
    """Create an alert rule for an assigned patient's active plan."""

    try:
        with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
            _clinician_context(cur, clinician_id)

            cur.execute(
                """SELECT
                       mp.plan_id,
                       mp.patient_id,
                       mp.status
                   FROM public.monitoring_plan mp
                   JOIN public.patient p
                       ON p.patient_id = mp.patient_id
                   WHERE mp.plan_id = %s
                     AND p.clinician_id = %s""",
                (
                    body.plan_id,
                    clinician_id,
                ),
            )

            plan = cur.fetchone()

            if plan is None:
                raise HTTPException(
                    404,
                    'Monitoring plan not found',
                )

            if plan['status'] != 'ACTIVE':
                raise HTTPException(
                    409,
                    'Alert rules can only be created for active monitoring plans',
                )

            _validate_alert_rule_context(cur, body)

            cur.execute(
                """INSERT INTO public.alert_rule (
                       plan_id,
                       vital_type_id,
                       rule_type,
                       measured_component,
                       context_type,
                       context_value,
                       low_limit,
                       high_limit,
                       rule_parameters,
                       severity,
                       evaluation_window,
                       escalation_delay_minutes,
                       enabled
                   )
                   VALUES (
                       %s, %s, %s, %s, %s, %s,
                       %s, %s, %s, %s, %s, %s, %s
                   )
                   RETURNING *""",
                (
                    body.plan_id,
                    body.vital_type_id,
                    body.rule_type,
                    body.measured_component,
                    body.context_type,
                    body.context_value,
                    body.low_limit,
                    body.high_limit,
                    (
                        Jsonb(body.rule_parameters)
                        if body.rule_parameters is not None
                        else None
                    ),
                    body.severity,
                    body.evaluation_window,
                    body.escalation_delay_minutes,
                    body.enabled,
                ),
            )

            return cur.fetchone()

    except UniqueViolation as exc:
        raise HTTPException(
            409,
            'An alert rule conflicts with an existing rule',
        ) from exc

    except (
        CheckViolation,
        ForeignKeyViolation,
        RaiseException,
        NumericValueOutOfRange,
    ) as exc:
        raise HTTPException(
            422,
            'Alert rule violates database integrity requirements',
        ) from exc
@router.patch('/alert-rules/{rule_id}')
def update_alert_rule(
    rule_id: int,
    body: AlertRuleUpdate,
    clinician_id: int = Depends(get_current_clinician),
):
    """Update permitted fields of an assigned patient's alert rule."""

    if rule_id < 1:
        raise HTTPException(422, 'Invalid alert rule ID')

    updates = body.model_dump(exclude_unset=True)

    allowed_fields = {
        'low_limit',
        'high_limit',
        'rule_parameters',
        'severity',
        'evaluation_window',
        'escalation_delay_minutes',
        'enabled',
        'context_type',
        'context_value',
    }

    if not updates or not set(updates).issubset(allowed_fields):
        raise HTTPException(
            422,
            'Invalid alert rule update fields',
        )

    try:
        with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
            _clinician_context(cur, clinician_id)

            cur.execute(
                """SELECT
                       r.*,
                       mp.status AS plan_status
                   FROM public.alert_rule r
                   JOIN public.monitoring_plan mp
                       ON mp.plan_id = r.plan_id
                   JOIN public.patient p
                       ON p.patient_id = mp.patient_id
                   WHERE r.rule_id = %s
                     AND p.clinician_id = %s
                   FOR UPDATE OF r""",
                (
                    rule_id,
                    clinician_id,
                ),
            )

            existing = cur.fetchone()

            if existing is None:
                raise HTTPException(
                    404,
                    'Alert rule not found',
                )

            if existing['plan_status'] != 'ACTIVE':
                raise HTTPException(
                    409,
                    'Alert rules can only be updated for active monitoring plans',
                )

            merged = {
                field: existing[field]
                for field in AlertRuleCreate.model_fields
            }

            merged.update(updates)

            try:
                validated = AlertRuleCreate.model_validate(merged)

            except ValidationError as exc:
                raise HTTPException(
                    422,
                    detail=[
                        {
                            'field': '.'.join(
                                str(part)
                                for part in error['loc']
                            ),
                            'message': error['msg'],
                        }
                        for error in exc.errors()
                    ],
                ) from exc

            _validate_alert_rule_context(cur, validated)

            validated_data = validated.model_dump()

            if (
                validated_data['rule_parameters']
                != existing['rule_parameters']
            ):
                updates['rule_parameters'] = (
                    validated_data['rule_parameters']
                )

            assignments = []
            values = []

            for field in updates:
                value = validated_data[field]

                if field == 'rule_parameters' and value is not None:
                    value = Jsonb(value)

                assignments.append(f'{field} = %s')
                values.append(value)

            values.append(rule_id)

            cur.execute(
                f"""UPDATE public.alert_rule
                    SET {', '.join(assignments)}
                    WHERE rule_id = %s
                    RETURNING *""",
                tuple(values),
            )

            updated = cur.fetchone()

            if updated is None:
                raise HTTPException(
                    404,
                    'Alert rule not found',
                )

            return updated

    except UniqueViolation as exc:
        raise HTTPException(
            409,
            'Alert rule conflicts with an existing rule',
        ) from exc

    except (
        CheckViolation,
        ForeignKeyViolation,
        RaiseException,
        NumericValueOutOfRange,
    ) as exc:
        raise HTTPException(
            422,
            'Alert rule violates database integrity requirements',
        ) from exc
@router.get('/alerts/{alert_id}')
def get_alert_detail(alert_id: int, clinician_id: int = Depends(get_current_clinician)):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)
        cur.execute(
            """SELECT a.*, p.first_name || ' ' || p.last_name AS patient_name,
                      vt.vital_name, vt.canonical_unit, r.rule_type, r.measured_component,
                      c.first_name || ' ' || c.last_name AS clinician_name,
                      r.low_limit, r.high_limit, r.rule_parameters
               FROM alert a JOIN patient p ON p.patient_id=a.patient_id
               LEFT JOIN clinician c ON c.clinician_id=a.clinician_id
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
                      vr.numeric_value, vr.raw_value, bp.systolic, bp.diastolic,
                      r.measured_component,
                      COALESCE((
                          e.evidence_type = 'THRESHOLD' AND r.rule_type = 'THRESHOLD' AND rp.plan_id IS NOT NULL
                          AND vr.quality_status = 'VALID' AND vr.recorded_at <= e.evaluated_at
                          AND (NOT COALESCE(e.evidence_details ? 'component', FALSE)
                               OR e.evidence_details->>'component' IS NOT DISTINCT FROM r.measured_component)
                          AND observed.value = e.observed_value
                          AND (r.low_limit IS NOT NULL OR r.high_limit IS NOT NULL)
                          AND (r.low_limit IS NULL OR observed.value >= r.low_limit)
                          AND (r.high_limit IS NULL OR observed.value <= r.high_limit)
                          AND (r.context_type IS NULL OR EXISTS (
                              SELECT 1 FROM reading_context rc
                              WHERE rc.reading_id = vr.reading_id AND rc.context_type = r.context_type
                                AND rc.context_value = r.context_value
                          ))
                      ), FALSE) AS within_current_limits
               FROM alert_evidence e
               JOIN alert a ON a.alert_id=e.alert_id
               LEFT JOIN vital_reading vr ON vr.reading_id=e.reading_id
                   AND vr.patient_id=a.patient_id AND vr.vital_type_id=a.vital_type_id
               LEFT JOIN blood_pressure_detail bp ON bp.reading_id=vr.reading_id
               LEFT JOIN alert_rule r ON r.rule_id=e.rule_id AND r.vital_type_id=a.vital_type_id
               LEFT JOIN monitoring_plan rp ON rp.plan_id=r.plan_id AND rp.patient_id=a.patient_id
               CROSS JOIN LATERAL (
                   SELECT CASE r.measured_component
                       WHEN 'SYSTOLIC' THEN bp.systolic
                       WHEN 'DIASTOLIC' THEN bp.diastolic
                       ELSE CASE WHEN a.vital_type_id <> 1 THEN vr.numeric_value END
                   END AS value
               ) observed
               WHERE e.alert_id=%s ORDER BY e.evaluated_at DESC""", (alert_id,)
        )
        evidence = cur.fetchall()
        cur.execute(
            """SELECT history_id, previous_status, new_status, changed_at,
                      changed_by_actor_type, changed_by_clinician_id, change_reason,
                      c.first_name || ' ' || c.last_name AS clinician_name
               FROM alert_status_history h
               LEFT JOIN clinician c ON c.clinician_id=h.changed_by_clinician_id
               WHERE h.alert_id=%s ORDER BY changed_at, history_id""", (alert_id,)
        )
        history = cur.fetchall()
        cur.execute(
            """SELECT cr.review_id, cr.clinician_id, reviewed_at, review_outcome, review_summary,
                      c.first_name || ' ' || c.last_name AS clinician_name
               FROM clinical_review cr LEFT JOIN clinician c ON c.clinician_id=cr.clinician_id
               WHERE cr.alert_id=%s ORDER BY reviewed_at DESC""", (alert_id,)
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

def _fetch_clinical_reviews(
    clinician_id: int,
    patient_id: int | None,
    review_outcome: str | None,
    limit: int,
    offset: int,
):
    """Retrieve reviews belonging to currently assigned patients."""

    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)

        if patient_id is not None:
            cur.execute(
                """SELECT patient_id
                   FROM public.patient
                   WHERE patient_id = %s
                     AND clinician_id = %s""",
                (patient_id, clinician_id),
            )

            if cur.fetchone() is None:
                raise HTTPException(404, 'Patient not found')

        cur.execute(
            """SELECT
                   cr.review_id,
                   cr.alert_id,
                   a.patient_id,
                   p.first_name || ' ' || p.last_name AS patient_name,
                   cr.clinician_id,
                   c.first_name || ' ' || c.last_name AS clinician_name,
                   cr.reviewed_at,
                   cr.review_outcome,
                   cr.review_summary,
                   a.vital_type_id,
                   vt.vital_name,
                   a.severity AS alert_severity,
                   a.status AS alert_status
               FROM public.clinical_review cr
               LEFT JOIN public.clinician c ON c.clinician_id=cr.clinician_id
               JOIN public.alert a
                   ON a.alert_id = cr.alert_id
               JOIN public.patient p
                   ON p.patient_id = a.patient_id
               JOIN public.vital_type vt
                   ON vt.vital_type_id = a.vital_type_id
               WHERE p.clinician_id = %s
                 AND (%s::bigint IS NULL OR a.patient_id = %s)
                 AND (%s::text IS NULL OR cr.review_outcome = %s)
               ORDER BY cr.reviewed_at DESC, cr.review_id DESC
               LIMIT %s OFFSET %s""",
            (
                clinician_id,
                patient_id,
                patient_id,
                review_outcome,
                review_outcome,
                limit,
                offset,
            ),
        )

        return cur.fetchall()


@router.get('/clinical-reviews')
def list_clinical_reviews(
    patient_id: int | None = Query(default=None, ge=1),
    review_outcome: str | None = Query(
        default=None,
        pattern=(
            '^(NO_ACTION_NEEDED|CONTINUE_MONITORING|'
            'FOLLOW_UP_REQUIRED|PATIENT_CONTACTED|FALSE_ALARM)$'
        ),
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    return _fetch_clinical_reviews(
        clinician_id,
        patient_id,
        review_outcome,
        limit,
        offset,
    )


@router.get('/patients/{patient_id}/reviews')
def list_patient_clinical_reviews(
    patient_id: int,
    review_outcome: str | None = Query(
        default=None,
        pattern=(
            '^(NO_ACTION_NEEDED|CONTINUE_MONITORING|'
            'FOLLOW_UP_REQUIRED|PATIENT_CONTACTED|FALSE_ALARM)$'
        ),
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    if patient_id < 1:
        raise HTTPException(422, 'Invalid patient ID')

    return _fetch_clinical_reviews(
        clinician_id,
        patient_id,
        review_outcome,
        limit,
        offset,
    )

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

@router.get('/patients/{patient_id}/notes')
def list_patient_clinical_notes(
    patient_id: int,
    note_type: str | None = Query(
        default=None,
        pattern='^(OBSERVATION|ASSESSMENT|PLAN|PATIENT_CONTACT|GENERAL)$',
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    """Retrieve clinical notes for an assigned patient."""

    if patient_id < 1:
        raise HTTPException(422, 'Invalid patient ID')

    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _clinician_context(cur, clinician_id)

        cur.execute(
            """SELECT patient_id
               FROM public.patient
               WHERE patient_id = %s
                 AND clinician_id = %s""",
            (patient_id, clinician_id),
        )

        if cur.fetchone() is None:
            raise HTTPException(404, 'Patient not found')

        cur.execute(
            """SELECT
                   n.note_id,
                   n.patient_id,
                   p.first_name || ' ' || p.last_name AS patient_name,
                   n.clinician_id,
                   c.first_name || ' ' || c.last_name AS clinician_name,
                   n.review_id,
                   n.note_type,
                   n.note_text,
                   n.note_details,
                   n.created_at
               FROM public.clinical_note n
               LEFT JOIN public.clinician c ON c.clinician_id=n.clinician_id
               JOIN public.patient p
                   ON p.patient_id = n.patient_id
               WHERE n.patient_id = %s
                 AND p.clinician_id = %s
                 AND (%s::text IS NULL OR n.note_type = %s)
               ORDER BY n.created_at DESC, n.note_id DESC
               LIMIT %s OFFSET %s""",
            (
                patient_id,
                clinician_id,
                note_type,
                note_type,
                limit,
                offset,
            ),
        )

        return cur.fetchall()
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
        rows = cur.fetchall()
        for row in rows:
            row["display_description"] = describe_demo_follow_up(dict(row))["description"]
        return rows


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
            """SELECT followup_id, status, assigned_at
               FROM follow_up
               WHERE followup_id = %s
               FOR UPDATE""",
            (followup_id,),
        )
        existing = cur.fetchone()

        if existing is None:
            raise HTTPException(404, 'Follow-up not found')

        if existing['status'] != 'OPEN':
            raise HTTPException(
                409, 'Finalized follow-ups cannot be modified'
            )

        if (
            'due_at' in changes
            and changes['due_at'] < existing['assigned_at']
        ):
            raise HTTPException(
                422, 'Due date cannot precede assignment date'
            )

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
def patient_follow_ups(
    followup_status: str | None = Query(
        default=None,
        alias='status',
        pattern='^(OPEN|COMPLETED|CANCELLED)$',
    ),
    overdue_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    patient_id: int = Depends(get_current_patient),
):
    """Return patient-facing follow-ups for the authenticated patient."""

    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _patient_context(cur, patient_id)

        cur.execute(
            """SELECT
                   f.followup_id,
                   f.followup_type,
                   f.description,
                   f.assigned_at,
                   f.due_at,
                   f.status,
                   f.completed_at,
                   (
                       f.status = 'OPEN'
                       AND f.due_at < CURRENT_TIMESTAMP
                   ) AS is_overdue
               FROM public.follow_up f
               WHERE f.patient_id = %s
                 AND (
                     %s::text IS NULL
                     OR f.status = %s
                 )
                 AND (
                     NOT %s
                     OR (
                         f.status = 'OPEN'
                         AND f.due_at < CURRENT_TIMESTAMP
                     )
                 )
               ORDER BY (f.status = 'OPEN') DESC,
                        CASE WHEN f.status = 'OPEN' THEN f.due_at END ASC,
                        CASE WHEN f.status <> 'OPEN' THEN f.due_at END DESC,
                        f.followup_id DESC
               LIMIT %s OFFSET %s""",
            (
                patient_id,
                followup_status,
                followup_status,
                overdue_only,
                limit,
                offset,
            ),
        )

        return [describe_demo_follow_up(row) for row in cur.fetchall()]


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
            return fetch_notifications(
                cur, actor['clinician_id'], limit, clinician=True, unread_only=unread_only, offset=offset,
            )

        _patient_context(cur, actor['patient_id'])
        return fetch_patient_notifications(
            cur, actor['patient_id'], limit, unread_only=unread_only, offset=offset,
        )


@router.get('/my/notifications')
def patient_notifications(
    unread_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    patient_id: int = Depends(get_current_patient),
):
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:

        _patient_context(cur, patient_id)

        return fetch_patient_notifications(cur, patient_id, limit, unread_only=unread_only)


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
