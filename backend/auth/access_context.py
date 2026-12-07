from fastapi import HTTPException, status


def set_patient_context(cur, patient_id: int) -> None:
    """Set the transaction-local database role and patient identity."""

    cur.execute("SET LOCAL ROLE vitanex_patient")
    cur.execute(
        "SELECT set_config('app.patient_id', %s, true)",
        (str(patient_id),),
    )
    cur.execute(
        "SELECT set_config('app.clinician_id', '', true)"
    )


def set_clinician_context(cur, clinician_id: int) -> None:
    """Set the transaction-local database role and clinician identity."""

    cur.execute("SET LOCAL ROLE vitanex_clinician")
    cur.execute(
        "SELECT set_config('app.clinician_id', %s, true)",
        (str(clinician_id),),
    )
    cur.execute(
        "SELECT set_config('app.patient_id', '', true)"
    )


def set_patient_access_context(
    cur,
    patient_id: int,
    clinician_id: int | None = None,
) -> None:
    """Establish the database role and validate patient access."""

    if clinician_id is None:
        set_patient_context(cur, patient_id)
        return

    set_clinician_context(cur, clinician_id)

    cur.execute(
        """
        SELECT patient_id
        FROM public.patient
        WHERE patient_id = %s
          AND clinician_id = %s
        """,
        (patient_id, clinician_id),
    )

    if cur.fetchone() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found",
        )
