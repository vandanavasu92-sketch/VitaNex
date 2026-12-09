from datetime import date, datetime, timedelta, timezone
from typing import Literal
from fastapi import Query

from pydantic import ValidationError
from psycopg import errors

from backend.schemas.monitoring import (
    MonitoringPlanCreate,
    MonitoringPlanUpdate,
    MonitoringScheduleCreate,
    MonitoringScheduleUpdate,
)

from fastapi import APIRouter, Depends, HTTPException

from backend.auth.security import get_current_patient
from backend.db.connection import get_api_connection
from backend.services.monitoring_adherence import calculate_monitoring_adherence
from backend.auth.access_context import set_patient_access_context
from backend.api.vitals import validate_device

router = APIRouter(prefix="/patients/me", tags=["Monitoring"])


@router.get(
    "/monitoring-plan",
    responses={
        401: {"description": "Invalid or expired authentication token"},
        404: {"description": "No active monitoring plan found"},
    },
)
def get_my_monitoring_plan(patient_id: int = Depends(get_current_patient)):
    return fetch_active_monitoring_plan(patient_id)


def fetch_active_monitoring_plan(
    patient_id: int,
    *,
    clinician_id: int | None = None,
):
    """Retrieve the active monitoring plan for an authorized patient."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_access_context(
                    cur, patient_id, clinician_id
                )

                cur.execute(
                    """
                    SELECT p.plan_id, p.patient_id, p.clinician_id, p.plan_name,
                           p.start_date, p.end_date, p.status, p.created_at,
                           c.first_name || ' ' || c.last_name AS clinician_name,
                           pt.clinician_id AS assigned_clinician_id,
                           assigned.first_name || ' ' || assigned.last_name AS assigned_clinician_name,
                           CASE WHEN p.start_date > (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date THEN 'NOT_STARTED'
                                WHEN p.end_date < (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date THEN 'EXPIRED'
                                ELSE p.status END AS effective_status
                    FROM public.monitoring_plan p
                    JOIN public.patient pt ON pt.patient_id = p.patient_id
                    LEFT JOIN public.clinician assigned ON assigned.clinician_id = pt.clinician_id
                    LEFT JOIN public.clinician c ON c.clinician_id = p.clinician_id
                    WHERE p.patient_id = %s AND p.status = 'ACTIVE'
                    """,
                    (patient_id,),
                )
                plan = cur.fetchone()

    if plan is None:
        raise HTTPException(
            status_code=404,
            detail="No active monitoring plan found",
        )

    return plan

@router.get(
    "/monitoring-schedules",
    responses={
        401: {"description": "Invalid or expired authentication token"},
    },
)
def get_my_monitoring_schedules(
    patient_id: int = Depends(get_current_patient),
):
    return fetch_active_monitoring_schedules(patient_id)


def fetch_active_monitoring_schedules(
    patient_id: int,
    *,
    clinician_id: int | None = None,
):
    """Retrieve active monitoring schedules for an authorized patient."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_access_context(
                    cur, patient_id, clinician_id
                )

                cur.execute(
                    """
                    SELECT
                        s.schedule_id, s.plan_id, s.vital_type_id,
                        vt.vital_name, vt.canonical_unit,
                        s.frequency_type, s.scheduled_time, s.days_of_week,
                        s.interval_minutes, s.grace_period_minutes,
                        s.escalation_delay_minutes, s.expected_source,
                        s.device_id, d.device_name, s.schedule_status, s.effective_from
                    FROM public.monitoring_schedule AS s
                    JOIN public.monitoring_plan AS p
                        ON p.plan_id = s.plan_id
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = s.vital_type_id
                    LEFT JOIN public.device d
                        ON d.device_id = s.device_id AND d.patient_id = p.patient_id
                    WHERE p.patient_id = %s
                      AND p.status = 'ACTIVE'
                      AND s.schedule_status = 'ACTIVE'
                    ORDER BY s.schedule_id
                    """,
                    (patient_id,),
                )
                return cur.fetchall()


def lock_monitoring_lifecycle(cur):
    """Serialize monitoring changes with occurrence generation."""
    cur.execute("SELECT pg_advisory_xact_lock(72631, 2)")


def create_monitoring_plan(
    patient_id: int,
    clinician_id: int,
    payload: MonitoringPlanCreate,
):
    """Create an active monitoring plan for an assigned patient."""

    try:
        with get_api_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    set_patient_access_context(
                        cur, patient_id, clinician_id
                    )

                    lock_monitoring_lifecycle(cur)

                    cur.execute(
                        """
                        INSERT INTO public.monitoring_plan (
                            patient_id,
                            clinician_id,
                            plan_name,
                            start_date,
                            end_date,
                            status
                        )
                        VALUES (%s, %s, %s, %s, %s, 'ACTIVE')
                        RETURNING
                            plan_id,
                            patient_id,
                            clinician_id,
                            plan_name,
                            start_date,
                            end_date,
                            status,
                            created_at
                        """,
                        (
                            patient_id,
                            clinician_id,
                            payload.plan_name,
                            payload.start_date,
                            payload.end_date,
                        ),
                    )

                    plan = cur.fetchone()

        return plan

    except errors.UniqueViolation as exc:
        if exc.diag.constraint_name == "ux_one_active_monitoring_plan":
            raise HTTPException(
                status_code=409,
                detail="Patient already has an active monitoring plan",
            ) from exc
        raise

    except errors.CheckViolation as exc:
        raise HTTPException(
            status_code=422,
            detail="Monitoring plan violates database constraints",
        ) from exc

    except errors.InsufficientPrivilege as exc:
        raise HTTPException(
            status_code=403,
            detail="Monitoring plan creation is not permitted",
        ) from exc


def update_monitoring_plan(
    patient_id: int,
    clinician_id: int,
    plan_id: int,
    payload: MonitoringPlanUpdate,
):
    """Update an active monitoring plan owned by the clinician."""

    try:
        with get_api_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    set_patient_access_context(
                        cur, patient_id, clinician_id
                    )

                    lock_monitoring_lifecycle(cur)

                    cur.execute(
                        """
                        SELECT
                            plan_id,
                            patient_id,
                            clinician_id,
                            plan_name,
                            start_date,
                            end_date,
                            status,
                            created_at
                        FROM public.monitoring_plan
                        WHERE plan_id = %s
                          AND patient_id = %s
                          AND clinician_id = %s
                        FOR UPDATE
                        """,
                        (plan_id, patient_id, clinician_id),
                    )

                    existing = cur.fetchone()

                    if existing is None:
                        raise HTTPException(
                            status_code=404,
                            detail="Monitoring plan not found",
                        )

                    if existing["status"] != "ACTIVE":
                        raise HTTPException(
                            status_code=409,
                            detail="Only active monitoring plans can be updated",
                        )

                    changes = payload.model_dump(
                        exclude_unset=True
                    )

                    plan_name = changes.get(
                        "plan_name", existing["plan_name"]
                    )
                    start_date = changes.get(
                        "start_date", existing["start_date"]
                    )
                    end_date = changes.get(
                        "end_date", existing["end_date"]
                    )
                    status = changes.get(
                        "status", existing["status"]
                    )

                    if end_date is not None and end_date < start_date:
                        raise HTTPException(
                            status_code=422,
                            detail="End date cannot precede start date",
                        )

                    cur.execute(
                        """
                        UPDATE public.monitoring_plan
                        SET plan_name = %s,
                            start_date = %s,
                            end_date = %s,
                            status = %s
                        WHERE plan_id = %s
                          AND patient_id = %s
                          AND clinician_id = %s
                        RETURNING
                            plan_id,
                            patient_id,
                            clinician_id,
                            plan_name,
                            start_date,
                            end_date,
                            status,
                            created_at
                        """,
                        (
                            plan_name,
                            start_date,
                            end_date,
                            status,
                            plan_id,
                            patient_id,
                            clinician_id,
                        ),
                    )

                    updated = cur.fetchone()

                    if updated is None:
                        raise HTTPException(
                            status_code=404,
                            detail="Monitoring plan not found",
                        )

        return updated

    except errors.CheckViolation as exc:
        raise HTTPException(
            status_code=422,
            detail="Monitoring plan violates database constraints",
        ) from exc

    except errors.InsufficientPrivilege as exc:
        raise HTTPException(
            status_code=403,
            detail="Monitoring plan update is not permitted",
        ) from exc


def fetch_monitoring_plan_history(
    patient_id: int,
    clinician_id: int,
):
    """Retrieve monitoring plan history for an assigned patient."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_access_context(
                    cur, patient_id, clinician_id
                )

                cur.execute(
                    """
                    SELECT
                        p.plan_id, p.patient_id, p.clinician_id, p.plan_name,
                        p.start_date, p.end_date, p.status, p.created_at,
                        c.first_name || ' ' || c.last_name AS clinician_name
                    FROM public.monitoring_plan p
                    LEFT JOIN public.clinician c ON c.clinician_id = p.clinician_id
                    WHERE p.patient_id = %s
                    ORDER BY p.start_date DESC, p.plan_id DESC
                    """,
                    (patient_id,),
                )

                return cur.fetchall()


def lock_owned_monitoring_plan(
    cur,
    patient_id: int,
    clinician_id: int,
    plan_id: int,
):
    """Lock and validate the clinician-owned monitoring plan."""

    cur.execute(
        """
        SELECT plan_id, status
        FROM public.monitoring_plan
        WHERE plan_id = %s
          AND patient_id = %s
          AND clinician_id = %s
        FOR UPDATE
        """,
        (plan_id, patient_id, clinician_id),
    )

    plan = cur.fetchone()

    if plan is None:
        raise HTTPException(
            status_code=404,
            detail="Monitoring plan not found",
        )

    if plan["status"] != "ACTIVE":
        raise HTTPException(
            status_code=409,
            detail="Monitoring plan is not active",
        )

    return plan


def create_monitoring_schedule(
    patient_id: int,
    clinician_id: int,
    plan_id: int,
    payload: MonitoringScheduleCreate,
):
    """Create a schedule under an authorized active monitoring plan."""

    try:
        with get_api_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    set_patient_access_context(
                        cur, patient_id, clinician_id
                    )

                    lock_monitoring_lifecycle(cur)

                    lock_owned_monitoring_plan(
                        cur,
                        patient_id,
                        clinician_id,
                        plan_id,
                    )

                    if payload.device_id is not None:
                        validate_device(
                            cur,
                            patient_id,
                            payload.device_id,
                            payload.vital_type_id,
                        )

                    cur.execute(
                        """
                        INSERT INTO public.monitoring_schedule (
                            plan_id,
                            vital_type_id,
                            frequency_type,
                            scheduled_time,
                            days_of_week,
                            interval_minutes,
                            grace_period_minutes,
                            escalation_delay_minutes,
                            expected_source,
                            device_id,
                            schedule_status
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, 'ACTIVE'
                        )
                        RETURNING
                            schedule_id,
                            plan_id,
                            vital_type_id,
                            frequency_type,
                            scheduled_time,
                            days_of_week,
                            interval_minutes,
                            grace_period_minutes,
                            escalation_delay_minutes,
                            expected_source,
                            device_id,
                            schedule_status
                        """,
                        (
                            plan_id,
                            payload.vital_type_id,
                            payload.frequency_type,
                            payload.scheduled_time,
                            payload.days_of_week,
                            payload.interval_minutes,
                            payload.grace_period_minutes,
                            payload.escalation_delay_minutes,
                            payload.expected_source,
                            payload.device_id,
                        ),
                    )

                    schedule = cur.fetchone()

        return schedule

    except errors.UniqueViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="A matching monitoring schedule already exists",
        ) from exc

    except (
        errors.CheckViolation,
        errors.ForeignKeyViolation,
        errors.RaiseException,
    ) as exc:
        raise HTTPException(
            status_code=422,
            detail="Monitoring schedule violates database constraints",
        ) from exc

    except errors.InsufficientPrivilege as exc:
        raise HTTPException(
            status_code=403,
            detail="Monitoring schedule creation is not permitted",
        ) from exc


def update_monitoring_schedule(
    patient_id: int,
    clinician_id: int,
    plan_id: int,
    schedule_id: int,
    payload: MonitoringScheduleUpdate,
):
    """Update a schedule under a clinician-owned active plan."""

    try:
        with get_api_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    set_patient_access_context(
                        cur, patient_id, clinician_id
                    )

                    lock_monitoring_lifecycle(cur)

                    lock_owned_monitoring_plan(
                        cur,
                        patient_id,
                        clinician_id,
                        plan_id,
                    )

                    cur.execute(
                        """
                        SELECT
                            schedule_id,
                            plan_id,
                            vital_type_id,
                            frequency_type,
                            scheduled_time,
                            days_of_week,
                            interval_minutes,
                            grace_period_minutes,
                            escalation_delay_minutes,
                            expected_source,
                            device_id,
                            schedule_status
                        FROM public.monitoring_schedule
                        WHERE schedule_id = %s
                          AND plan_id = %s
                        """,
                        (schedule_id, plan_id),
                    )

                    existing = cur.fetchone()

                    if existing is None:
                        raise HTTPException(
                            status_code=404,
                            detail="Monitoring schedule not found",
                        )

                    if existing["schedule_status"] == "ENDED":
                        raise HTTPException(
                            status_code=409,
                            detail="Ended schedules cannot be updated",
                        )

                    cur.execute(
                        """
                        SELECT
                            schedule_id,
                            plan_id,
                            vital_type_id,
                            frequency_type,
                            scheduled_time,
                            days_of_week,
                            interval_minutes,
                            grace_period_minutes,
                            escalation_delay_minutes,
                            expected_source,
                            device_id,
                            schedule_status
                        FROM public.monitoring_schedule
                        WHERE schedule_id = %s
                          AND plan_id = %s
                        FOR UPDATE
                        """,
                        (schedule_id, plan_id),
                    )

                    existing = cur.fetchone()

                    if existing is None:
                        raise HTTPException(
                            status_code=409,
                            detail="Monitoring schedule is no longer editable",
                        )

                    if existing["schedule_status"] == "ENDED":
                        raise HTTPException(
                            status_code=409,
                            detail="Ended schedules cannot be updated",
                        )

                    changes = payload.model_dump(
                        exclude_unset=True
                    )

                    schedule_status = changes.pop(
                        "schedule_status",
                        existing["schedule_status"],
                    )

                    merged = {
                        field: existing[field]
                        for field in MonitoringScheduleCreate.model_fields
                    }

                    merged.update(changes)

                    try:
                        validated = (
                            MonitoringScheduleCreate.model_validate(
                                merged
                            )
                        )
                    except ValidationError as exc:
                        raise HTTPException(
                            status_code=422,
                            detail=exc.errors(
                                include_context=False,
                                include_input=False,
                                include_url=False,
                            ),
                        ) from exc

                    if validated.device_id is not None:
                        validate_device(
                            cur,
                            patient_id,
                            validated.device_id,
                            validated.vital_type_id,
                        )

                    cur.execute(
                        """
                        UPDATE public.monitoring_schedule
                        SET frequency_type = %s,
                            scheduled_time = %s,
                            days_of_week = %s,
                            interval_minutes = %s,
                            grace_period_minutes = %s,
                            escalation_delay_minutes = %s,
                            expected_source = %s,
                            device_id = %s,
                            schedule_status = %s
                        WHERE schedule_id = %s
                          AND plan_id = %s
                        RETURNING
                            schedule_id,
                            plan_id,
                            vital_type_id,
                            frequency_type,
                            scheduled_time,
                            days_of_week,
                            interval_minutes,
                            grace_period_minutes,
                            escalation_delay_minutes,
                            expected_source,
                            device_id,
                            schedule_status
                        """,
                        (
                            validated.frequency_type,
                            validated.scheduled_time,
                            validated.days_of_week,
                            validated.interval_minutes,
                            validated.grace_period_minutes,
                            validated.escalation_delay_minutes,
                            validated.expected_source,
                            validated.device_id,
                            schedule_status,
                            schedule_id,
                            plan_id,
                        ),
                    )

                    updated = cur.fetchone()

                    if updated is None:
                        raise HTTPException(
                            status_code=409,
                            detail="Monitoring schedule is no longer editable",
                        )

        return updated

    except errors.UniqueViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="A matching monitoring schedule already exists",
        ) from exc

    except (
        errors.CheckViolation,
        errors.ForeignKeyViolation,
        errors.RaiseException,
    ) as exc:
        raise HTTPException(
            status_code=422,
            detail="Monitoring schedule violates database constraints",
        ) from exc

    except errors.InsufficientPrivilege as exc:
        raise HTTPException(
            status_code=403,
            detail="Monitoring schedule update is not permitted",
        ) from exc


def fetch_monitoring_plan_schedules(
    patient_id: int,
    clinician_id: int,
    plan_id: int,
):
    """Retrieve all schedules for an authorized monitoring plan."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_access_context(
                    cur, patient_id, clinician_id
                )

                cur.execute(
                    """
                    SELECT plan_id
                    FROM public.monitoring_plan
                    WHERE plan_id = %s
                      AND patient_id = %s
                    """,
                    (plan_id, patient_id),
                )

                if cur.fetchone() is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Monitoring plan not found",
                    )

                cur.execute(
                    """
                    SELECT
                        s.schedule_id,
                        s.plan_id,
                        s.vital_type_id,
                        vt.vital_name,
                        vt.canonical_unit,
                        s.frequency_type,
                        s.scheduled_time,
                        s.days_of_week,
                        s.interval_minutes,
                        s.grace_period_minutes,
                        s.escalation_delay_minutes,
                        s.expected_source,
                        s.device_id, d.device_name,
                        s.schedule_status, s.effective_from
                    FROM public.monitoring_schedule AS s
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = s.vital_type_id
                    JOIN public.monitoring_plan p ON p.plan_id = s.plan_id
                    LEFT JOIN public.device d
                        ON d.device_id = s.device_id AND d.patient_id = p.patient_id
                    WHERE s.plan_id = %s
                    ORDER BY
                        CASE s.schedule_status
                            WHEN 'ACTIVE' THEN 1
                            WHEN 'PAUSED' THEN 2
                            WHEN 'ENDED' THEN 3
                        END,
                        s.schedule_id
                    """,
                    (plan_id,),
                )

                return cur.fetchall()


def monitoring_date_window(
    from_date,
    to_date,
    *,
    allow_future=False,
):
    today = datetime.now(timezone.utc).date()

    if (from_date is None) != (to_date is None):
        raise HTTPException(
            422, "Provide both from_date and to_date, or neither"
        )

    if from_date is None:
        from_date = today - timedelta(days=29)
        to_date = today + timedelta(days=7) if allow_future else today

    if from_date > to_date or (to_date - from_date).days > 365:
        raise HTTPException(
            422, "Date range must be ordered and at most 366 days"
        )

    if not allow_future and to_date > today:
        raise HTTPException(
            422, "Adherence cannot include future dates"
        )

    return from_date, to_date


def fetch_monitoring_occurrences(
    patient_id,
    from_date=None,
    to_date=None,
    vital_type_id=None,
    status=None,
    limit=50,
    offset=0,
    *,
    clinician_id=None,
):
    """Retrieve scheduled occurrences for an authorized patient."""

    start, end = monitoring_date_window(
        from_date, to_date, allow_future=True
    )

    schedule_conditions = ["p.patient_id = %s"]
    schedule_params = [patient_id]

    if vital_type_id is not None:
        schedule_conditions.append("s.vital_type_id = %s")
        schedule_params.append(vital_type_id)

    occurrence_conditions = [
        "o.schedule_id = a.schedule_id",
        "o.due_at >= %s::date",
        "o.due_at < (%s::date + 1)",
    ]

    occurrence_params = [start, end]

    if status is not None:
        occurrence_conditions.append("o.status = %s")
        occurrence_params.append(status)

    schedule_where = " AND ".join(schedule_conditions)
    occurrence_where = " AND ".join(occurrence_conditions)

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_access_context(
                    cur, patient_id, clinician_id
                )

                cur.execute("SET LOCAL TIME ZONE 'UTC'")

                cur.execute(
                    f"""
                    WITH authorized_schedules AS MATERIALIZED (
                        SELECT
                            s.schedule_id,
                            s.plan_id,
                            s.vital_type_id
                        FROM public.monitoring_plan p
                        JOIN public.monitoring_schedule s
                            USING (plan_id)
                        WHERE {schedule_where}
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
                        WHERE {occurrence_where}
                        ORDER BY
                            o.due_at DESC,
                            o.occurrence_id DESC
                        LIMIT %s
                    ) o
                    ORDER BY
                        o.due_at DESC,
                        o.occurrence_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    (
                        *schedule_params,
                        *occurrence_params,
                        limit + offset,
                        limit,
                        offset,
                    ),
                )

                return cur.fetchall()


def fetch_monitoring_adherence(
    patient_id,
    from_date=None,
    to_date=None,
    vital_type_id=None,
    *,
    clinician_id=None,
):
    """Calculate historical adherence for an authorized patient."""

    start, end = monitoring_date_window(from_date, to_date)

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_access_context(
                    cur, patient_id, clinician_id
                )
                cur.execute("SET LOCAL TIME ZONE 'UTC'")

                return calculate_monitoring_adherence(
                    cur,
                    start,
                    end,
                    patient_id=patient_id,
                    vital_type_id=vital_type_id,
                )


@router.get("/monitoring-occurrences")
def get_my_monitoring_occurrences(
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    vital_type_id: int | None = Query(default=None, ge=1, le=9),
    status: Literal[
        "PENDING", "COMPLETED", "MISSED", "CANCELLED"
    ] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=2147483647),
    patient_id: int = Depends(get_current_patient),
):
    return fetch_monitoring_occurrences(
        patient_id,
        from_date,
        to_date,
        vital_type_id,
        status,
        limit,
        offset,
    )


@router.get("/monitoring-adherence")
def get_my_monitoring_adherence(
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    vital_type_id: int | None = Query(default=None, ge=1, le=9),
    patient_id: int = Depends(get_current_patient),
):
    return fetch_monitoring_adherence(
        patient_id,
        from_date,
        to_date,
        vital_type_id,
    )
