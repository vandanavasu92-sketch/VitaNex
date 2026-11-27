from fastapi import APIRouter, Depends

from backend.auth.security import get_current_patient
from backend.db.connection import get_api_connection

router = APIRouter(prefix="/patients/me", tags=["Patient Devices"])


@router.get(
    "/devices",
    responses={
        401: {"description": "Invalid or expired authentication token"},
    },
)
def get_my_devices(patient_id: int = Depends(get_current_patient)):
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE vitanex_patient")
                cur.execute(
                    "SELECT set_config('app.patient_id', %s, true)",
                    (str(patient_id),),
                )
                cur.execute(
                    "SELECT set_config('app.clinician_id', '', true)"
                )
                cur.execute(
                    """
                    SELECT
                        device_id, device_type, device_name,
                        current_status, battery_level, last_sync_at,
                        sync_timeout_minutes, registered_at
                    FROM public.device
                    WHERE patient_id = %s
                    ORDER BY device_id
                    """,
                    (patient_id,),
                )
                return cur.fetchall()
