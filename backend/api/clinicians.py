
from fastapi import APIRouter, Depends, HTTPException

from backend.auth.security import get_current_clinician
from backend.db.connection import get_api_connection

router = APIRouter(prefix="/clinicians", tags=["Clinicians"])


def set_clinician_context(cur, clinician_id: int):
    cur.execute("SET LOCAL ROLE vitanex_clinician")

    cur.execute(
        "SELECT set_config('app.clinician_id', %s, true)",
        (str(clinician_id),),
    )

    cur.execute(
        "SELECT set_config('app.patient_id', '', true)"
    )


@router.get("/me")
def get_my_profile(
    clinician_id: int = Depends(get_current_clinician),
):
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                cur.execute(
                    """
                    SELECT clinician_id, first_name, last_name, email
                    FROM public.clinician
                    WHERE clinician_id = %s
                    """,
                    (clinician_id,),
                )

                clinician = cur.fetchone()

    if clinician is None:
        raise HTTPException(
            status_code=404,
            detail="Clinician profile not found",
        )

    return clinician


@router.get("/patients")
def get_assigned_patients(
    clinician_id: int = Depends(get_current_clinician),
):
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                # PostgreSQL RLS restricts results to assigned patients.
                cur.execute(
                    """
                    SELECT patient_id, first_name, last_name,
                           email, clinician_id
                    FROM public.patient
                    ORDER BY patient_id
                    """
                )

                patients = cur.fetchall()

    return patients


@router.get("/patients/{patient_id}")
def get_assigned_patient(
    patient_id: int,
    clinician_id: int = Depends(get_current_clinician),
):
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                # RLS prevents access to unassigned patients.
                cur.execute(
                    """
                    SELECT patient_id, first_name, last_name,
                           email, clinician_id
                    FROM public.patient
                    WHERE patient_id = %s
                    """,
                    (patient_id,),
                )

                patient = cur.fetchone()

    if patient is None:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    return patient
