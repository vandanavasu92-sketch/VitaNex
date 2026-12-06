from fastapi import APIRouter, Depends, HTTPException, Query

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
                        device_identifier,
                        current_status, battery_level, last_sync_at,
                        sync_timeout_minutes, registered_at
                    FROM public.device
                    WHERE patient_id = %s
                    ORDER BY device_id
                    """,
                    (patient_id,),
                )
                return cur.fetchall()

@router.get(
    "/devices/{device_id}/status-history",
    responses={
        401: {"description": "Invalid or expired authentication token"},
        404: {"description": "Device not found"},
    },
)
def get_my_device_status_history(
    device_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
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
                    SELECT device_id
                    FROM public.device
                    WHERE device_id = %s AND patient_id = %s
                    """,
                    (device_id, patient_id),
                )
                if cur.fetchone() is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Device not found",
                    )

                cur.execute(
                    """
                    SELECT
                        device_event_id, device_id, event_type,
                        occurred_at, received_at, event_details
                    FROM public.device_status_history
                    WHERE device_id = %s
                    ORDER BY occurred_at DESC, device_event_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    (device_id, limit, offset),
                )
                return cur.fetchall()
