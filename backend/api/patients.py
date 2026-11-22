from fastapi import APIRouter, Depends, HTTPException

from backend.auth.security import get_current_patient
from backend.db.connection import get_api_connection

router = APIRouter(prefix="/patients", tags=["Patients"])


@router.get("/me")
def get_my_profile(patient_id: int = Depends(get_current_patient)):
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE vitanex_patient")
                cur.execute(
                    "SELECT set_config('app.patient_id', %s, true)",
                    (str(patient_id),),
                )
                # Existing PostgreSQL RLS filters this query automatically.
                cur.execute(
                    """
                    SELECT patient_id, first_name, last_name, email, clinician_id
                    FROM public.patient
                    """
                )
                patient = cur.fetchone()

    if patient is None:
        raise HTTPException(status_code=404, detail="Patient profile not found")
    return patient
