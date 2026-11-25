from datetime import datetime, timezone

import psycopg
from psycopg.types.json import Jsonb

from fastapi import APIRouter, Depends, HTTPException, status

from backend.auth.security import get_current_patient
from backend.db.connection import get_api_connection
from backend.schemas.vitals import VitalReadingCreate
from common.device_compatibility import is_device_compatible


router = APIRouter(
    prefix="/patients/me/vitals",
    tags=["Vital Measurements"],
)


CANONICAL_ORIGINAL_UNITS = {
    4: "mg/dL",
    5: "C",
    6: "kg",
}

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

def validate_recorded_at(recorded_at: datetime) -> datetime:
    """Validate the measurement timestamp and return its received time."""

    received_at = datetime.now(timezone.utc)

    if recorded_at > received_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Measurement timestamp cannot be in the future",
        )

    return received_at

def validate_device(
    cur,
    patient_id: int,
    device_id: int,
    vital_type_id: int,
) -> None:
    """Validate device ownership and vital-type compatibility."""

    cur.execute(
        """
        SELECT device_type
        FROM device
        WHERE device_id = %s
          AND patient_id = %s
        """,
        (device_id, patient_id),
    )

    device = cur.fetchone()

    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Device not found",
        )

    if not is_device_compatible(
        vital_type_id,
        device["device_type"],
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Device is incompatible with the selected vital type",
        )

def validate_reading_contexts(
    cur,
    reading: VitalReadingCreate,
) -> None:
    """Validate each reading context against PostgreSQL's rules."""

    for context in reading.contexts:
        cur.execute(
            """
            SELECT vitanex_is_valid_context(
                %s::smallint,
                %s::varchar,
                %s::varchar
            ) AS is_valid
            """,
            (
                reading.vital_type_id,
                context.context_type,
                context.context_value,
            ),
        )

        result = cur.fetchone()

        if result is None or result["is_valid"] is not True:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Invalid reading context: "
                    f"{context.context_type}={context.context_value}"
                ),
            )
def insert_vital_reading(
    cur,
    patient_id: int,
    reading: VitalReadingCreate,
    received_at: datetime,
) -> int:
    """Insert the parent reading and return its generated ID."""

    cur.execute(
        """
        INSERT INTO vital_reading (
            patient_id,
            vital_type_id,
            device_id,
            numeric_value,
            raw_value,
            original_unit,
            recorded_at,
            received_at,
            source,
            quality_status
        )
        VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s
        )
        RETURNING reading_id
        """,
        (
            patient_id,
            reading.vital_type_id,
            reading.device_id,
            reading.numeric_value,
            reading.raw_value,
            CANONICAL_ORIGINAL_UNITS.get(reading.vital_type_id),
            reading.recorded_at,
            received_at,
            reading.source,
            "VALID",
        ),
    )

    return cur.fetchone()["reading_id"]

def insert_vital_detail(
    cur,
    reading_id: int,
    reading: VitalReadingCreate,
) -> None:
    """Insert the detail row required by the selected vital type."""

    if reading.vital_type_id == 1:
        detail = reading.blood_pressure

        cur.execute(
            """
            INSERT INTO blood_pressure_detail (
                reading_id, systolic, diastolic
            )
            VALUES (%s, %s, %s)
            """,
            (reading_id, detail.systolic, detail.diastolic),
        )

    elif reading.vital_type_id == 8:
        detail = reading.steps

        cur.execute(
            """
            INSERT INTO step_aggregate (
                reading_id,
                activity_date,
                total_steps,
                completeness_status,
                activity_type
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                reading_id,
                detail.activity_date,
                detail.total_steps,
                detail.completeness_status,
                detail.activity_type,
            ),
        )

    elif reading.vital_type_id == 9:
        detail = reading.sleep

        cur.execute(
            """
            INSERT INTO sleep_session (
                reading_id,
                sleep_start,
                sleep_end,
                session_type,
                interruption_details
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                reading_id,
                detail.sleep_start,
                detail.sleep_end,
                detail.session_type,
                (
                    Jsonb(detail.interruption_details)
                    if detail.interruption_details is not None
                    else None
                ),
            ),
        )

def insert_reading_contexts(
    cur,
    reading_id: int,
    reading: VitalReadingCreate,
) -> None:
    """Insert the validated contexts associated with a reading."""

    for context in reading.contexts:
        cur.execute(
            """
            INSERT INTO reading_context (
                reading_id,
                context_type,
                context_value
            )
            VALUES (%s, %s, %s)
            """,
            (
                reading_id,
                context.context_type,
                context.context_value,
            ),
        )

@router.post("", status_code=status.HTTP_201_CREATED)
def create_vital_reading(
    reading: VitalReadingCreate,
    patient_id: int = Depends(get_current_patient),
):
    """Create a vital reading for the authenticated patient."""

    received_at = validate_recorded_at(reading.recorded_at)

    try:
        with get_api_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    set_patient_context(cur, patient_id)

                    if reading.source == "DEVICE":
                        validate_device(
                            cur,
                            patient_id,
                            reading.device_id,
                            reading.vital_type_id,
                        )

                    validate_reading_contexts(cur, reading)

                    reading_id = insert_vital_reading(
                        cur,
                        patient_id,
                        reading,
                        received_at,
                    )

                    insert_vital_detail(cur, reading_id, reading)
                    insert_reading_contexts(cur, reading_id, reading)

                    # Check deferred integrity triggers while the
                    # patient role and RLS context are still active.
                    cur.execute("SET CONSTRAINTS ALL IMMEDIATE")

    except (
        psycopg.IntegrityError,
        psycopg.errors.RaiseException,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reading conflicts with database integrity rules",
        ) from exc

    return {
        "reading_id": reading_id,
        "message": "Vital reading created successfully",
    }
