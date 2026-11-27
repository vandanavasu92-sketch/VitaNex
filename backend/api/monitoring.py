from fastapi import APIRouter, Depends, HTTPException

from backend.auth.security import get_current_patient
from backend.db.connection import get_api_connection

router = APIRouter(prefix="/patients/me", tags=["Monitoring"])


@router.get(
    "/monitoring-plan",
    responses={
        401: {"description": "Invalid or expired authentication token"},
        404: {"description": "No active monitoring plan found"},
    },
)
def get_my_monitoring_plan(patient_id: int = Depends(get_current_patient)):
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE vitanex_patient")
                cur.execute(
                    "SELECT set_config('app.patient_id', %s, true)",
                    (str(patient_id),),
                )
                cur.execute("SELECT set_config('app.clinician_id', '', true)")

                cur.execute(
                    """
                    SELECT plan_id, patient_id, clinician_id, plan_name,
                           start_date, end_date, status, created_at
                    FROM public.monitoring_plan
                    WHERE patient_id = %s AND status = 'ACTIVE'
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
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE vitanex_patient")
                cur.execute(
                    "SELECT set_config('app.patient_id', %s, true)",
                    (str(patient_id),),
                )
                cur.execute("SELECT set_config('app.clinician_id', '', true)")

                cur.execute(
                    """
                    SELECT
                        s.schedule_id, s.plan_id, s.vital_type_id,
                        vt.vital_name, vt.canonical_unit,
                        s.frequency_type, s.scheduled_time, s.days_of_week,
                        s.interval_minutes, s.grace_period_minutes,
                        s.escalation_delay_minutes, s.expected_source,
                        s.device_id, s.schedule_status
                    FROM public.monitoring_schedule AS s
                    JOIN public.monitoring_plan AS p
                        ON p.plan_id = s.plan_id
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = s.vital_type_id
                    WHERE p.patient_id = %s
                      AND p.status = 'ACTIVE'
                      AND s.schedule_status = 'ACTIVE'
                    ORDER BY s.schedule_id
                    """,
                    (patient_id,),
                )
                return cur.fetchall()
