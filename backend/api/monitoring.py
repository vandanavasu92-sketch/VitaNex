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
