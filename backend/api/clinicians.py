from typing import Literal
from backend.api.monitoring import (
    fetch_monitoring_occurrences,
    fetch_monitoring_adherence,
)

from backend.api.monitoring import (
    create_monitoring_schedule,
    update_monitoring_schedule,
    fetch_monitoring_plan_schedules,
)
from backend.schemas.monitoring import (
    MonitoringScheduleCreate,
    MonitoringScheduleUpdate,
)
from backend.schemas.monitoring import (
    MonitoringPlanCreate,
    MonitoringPlanUpdate,
)

from datetime import date, datetime

from fastapi import Query

from backend.api.devices import (
    fetch_patient_devices,
    fetch_device_status_history,
)

from backend.api.monitoring import (
    create_monitoring_plan,
    fetch_monitoring_plan_history,
    update_monitoring_plan,
    fetch_active_monitoring_plan,
    fetch_active_monitoring_schedules,
)

from backend.api.vitals import (
    fetch_vital_history,
    fetch_vital_reading,
)

from fastapi import APIRouter, Depends, HTTPException, Request
import os

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator
from psycopg import errors
from backend.auth.routes import password_hasher
from backend.auth.security import get_current_clinician
from backend.db.connection import get_api_connection
from backend.auth.access_context import set_clinician_context

router = APIRouter(prefix="/clinicians", tags=["Clinicians"])

class ClinicianProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    current_password: str | None = Field(
        default=None, max_length=128
    )

    @model_validator(mode="after")
    def check_fields(self):
        fields = self.model_fields_set

        if not fields.intersection({"email", "phone"}):
            raise ValueError("Provide email or phone")

        if "email" in fields and self.email is None:
            raise ValueError("Email cannot be null")

        if "current_password" in fields and "email" not in fields:
            raise ValueError(
                "Current password is only used for email changes"
            )

        if self.phone is not None:
            self.phone = self.phone.strip() or None

        return self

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
                    SELECT clinician_id, first_name, last_name, email,
                    specialty, phone, account_status, created_at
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
@router.patch("/me")
def update_my_profile(
    data: ClinicianProfileUpdate,
    request: Request,
    clinician_id: int = Depends(get_current_clinician)
):
    fields = data.model_fields_set

    try:
        with get_api_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:

                    # Retrieve and lock the authentication account.
                    cur.execute("SET LOCAL ROLE vitanex_auth")

                    cur.execute(
                        """
                        SELECT user_id, email, password_hash
                        FROM public.user_account
                        WHERE clinician_id = %s
                          AND role = 'CLINICIAN'
                          AND account_status = 'ACTIVE'
                        FOR UPDATE
                        """,
                        (clinician_id,)
                    )

                    account = cur.fetchone()

                    if account is None:
                        raise HTTPException(
                            401, "Invalid or inactive account"
                        )

                    # Apply clinician RLS context.
                    set_clinician_context(cur, clinician_id)

                    cur.execute(
                        """
                        SELECT email, account_status
                        FROM public.clinician
                        WHERE clinician_id = %s
                        """,
                        (clinician_id,)
                    )

                    old = cur.fetchone()

                    if old is None:
                        raise HTTPException(
                            404, "Clinician profile not found"
                        )

                    if old["account_status"] != "ACTIVE":
                        raise HTTPException(
                            403, "Inactive clinician profile"
                        )

                    if old["email"] != account["email"]:
                        raise HTTPException(
                            409,
                            "Profile and login email are inconsistent"
                        )

                    email = (
                        str(data.email).strip().lower()
                        if "email" in fields
                        else old["email"]
                    )

                    changed = email != old["email"]

                    # Validate email changes.
                    if changed:

                        if (
                            os.getenv(
                                "VITANEX_LOCAL_EMAIL_CHANGE_DEMO"
                            ) != "true"
                            or os.getenv("DB_NAME") != "vitanex"
                            or os.getenv("DB_HOST") not in (
                                "localhost", "127.0.0.1", "::1"
                            )
                            or request.client is None
                            or request.client.host not in (
                                "127.0.0.1", "::1"
                            )
                        ):
                            raise HTTPException(
                                403,
                                "Demo email change is disabled"
                            )

                        try:
                            verified = (
                                bool(data.current_password)
                                and password_hasher.verify(
                                    data.current_password,
                                    account["password_hash"]
                                )
                            )
                        except Exception:
                            verified = False

                        if not verified:
                            raise HTTPException(
                                403,
                                "Current password is required "
                                "and must be correct"
                            )

                        if len(email) > 255:
                            raise HTTPException(
                                422, "Email is too long"
                            )

                        cur.execute(
                            """
                            UPDATE public.clinician
                            SET email = %s
                            WHERE clinician_id = %s
                            """,
                            (email, clinician_id)
                        )

                        if cur.rowcount != 1:
                            raise HTTPException(
                                404, "Clinician profile not found"
                            )

                    # Update phone if supplied.
                    if "phone" in fields:

                        cur.execute(
                            """
                            UPDATE public.clinician
                            SET phone = %s
                            WHERE clinician_id = %s
                            """,
                            (data.phone, clinician_id)
                        )

                        if cur.rowcount != 1:
                            raise HTTPException(
                                404, "Clinician profile not found"
                            )

                    # Synchronize authentication email.
                    if changed:

                        cur.execute(
                            "SET LOCAL ROLE vitanex_auth"
                        )

                        cur.execute(
                            """
                            UPDATE public.user_account
                            SET email = %s
                            WHERE user_id = %s
                              AND clinician_id = %s
                              AND role = 'CLINICIAN'
                              AND account_status = 'ACTIVE'
                            """,
                            (
                                email,
                                account["user_id"],
                                clinician_id
                            )
                        )

                        if cur.rowcount != 1:
                            raise HTTPException(
                                409, "Login account update failed"
                            )

                        cur.execute(
                            "SET CONSTRAINTS ALL IMMEDIATE"
                        )

                    # Restore clinician context.
                    set_clinician_context(cur, clinician_id)

                    # Return updated profile.
                    cur.execute(
                        """
                        SELECT
                            clinician_id,
                            first_name,
                            last_name,
                            email,
                            specialty,
                            phone,
                            account_status,
                            created_at
                        FROM public.clinician
                        WHERE clinician_id = %s
                        """,
                        (clinician_id,)
                    )

                    updated = cur.fetchone()

                    if updated is None:
                        raise HTTPException(
                            404, "Clinician profile not found"
                        )

                    return updated

    except errors.UniqueViolation as exc:
        raise HTTPException(
            409, "Email is already registered"
        ) from exc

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
                    ORDER BY lower(first_name || ' ' || last_name), patient_id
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
                    SELECT p.patient_id, p.first_name, p.last_name,
                           p.email, p.clinician_id,
                           p.date_of_birth, p.phone,
                           p.account_status, p.created_at,
                           c.first_name || ' ' || c.last_name AS clinician_name
                    FROM public.patient p
                    LEFT JOIN public.clinician c ON c.clinician_id = p.clinician_id
                    WHERE p.patient_id = %s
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


@router.get("/patients/{patient_id}/vitals")
def get_patient_vital_history(
    patient_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=256),
    vital_type_id: int | None = Query(default=None, ge=1, le=9),
    recorded_from: datetime | None = None,
    recorded_to: datetime | None = None,
    measurement_from: date | None = None,
    measurement_to: date | None = None,
    clinician_id: int = Depends(get_current_clinician),
):
    """Return vital history for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(status_code=404, detail="Patient not found")

    return fetch_vital_history(
        patient_id=patient_id,
        limit=limit,
        cursor=cursor,
        vital_type_id=vital_type_id,
        recorded_from=recorded_from,
        recorded_to=recorded_to,
        measurement_from=measurement_from,
        measurement_to=measurement_to,
        clinician_id=clinician_id,
    )


@router.get("/patients/{patient_id}/vitals/{reading_id}")
def get_patient_vital_reading(
    patient_id: int,
    reading_id: int,
    clinician_id: int = Depends(get_current_clinician),
):
    """Return a specific vital reading for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(status_code=404, detail="Patient not found")

    return fetch_vital_reading(
        patient_id=patient_id,
        reading_id=reading_id,
        clinician_id=clinician_id,
    )


@router.get("/patients/{patient_id}/devices")
def get_patient_devices(
    patient_id: int,
    clinician_id: int = Depends(get_current_clinician),
):
    """Return registered devices for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(status_code=404, detail="Patient not found")

    return fetch_patient_devices(
        patient_id=patient_id,
        clinician_id=clinician_id,
    )


@router.get("/patients/{patient_id}/devices/{device_id}/status-history")
def get_patient_device_status_history(
    patient_id: int,
    device_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    """Return device status history for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(status_code=404, detail="Patient not found")

    return fetch_device_status_history(
        patient_id=patient_id,
        device_id=device_id,
        limit=limit,
        offset=offset,
        clinician_id=clinician_id,
    )


@router.get("/patients/{patient_id}/monitoring-plan")
def get_patient_monitoring_plan(
    patient_id: int,
    clinician_id: int = Depends(get_current_clinician),
):
    """Return the active monitoring plan for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(status_code=404, detail="Patient not found")

    return fetch_active_monitoring_plan(
        patient_id=patient_id,
        clinician_id=clinician_id,
    )


@router.get("/patients/{patient_id}/monitoring-schedules")
def get_patient_monitoring_schedules(
    patient_id: int,
    clinician_id: int = Depends(get_current_clinician),
):
    """Return active monitoring schedules for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(status_code=404, detail="Patient not found")

    return fetch_active_monitoring_schedules(
        patient_id=patient_id,
        clinician_id=clinician_id,
    )


@router.post(
    "/patients/{patient_id}/monitoring-plan",
    status_code=201,
    responses={
        401: {"description": "Invalid or expired authentication token"},
        403: {"description": "Plan creation is not permitted"},
        404: {"description": "Patient not found"},
        409: {"description": "Patient already has an active monitoring plan"},
    },
)
def create_patient_monitoring_plan(
    patient_id: int,
    payload: MonitoringPlanCreate,
    clinician_id: int = Depends(get_current_clinician),
):
    """Create a monitoring plan for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    return create_monitoring_plan(
        patient_id=patient_id,
        clinician_id=clinician_id,
        payload=payload,
    )


@router.patch(
    "/patients/{patient_id}/monitoring-plan/{plan_id}",
    responses={
        401: {"description": "Invalid or expired authentication token"},
        403: {"description": "Plan update is not permitted"},
        404: {"description": "Patient or monitoring plan not found"},
        409: {"description": "Monitoring plan is no longer active"},
    },
)
def update_patient_monitoring_plan(
    patient_id: int,
    plan_id: int,
    payload: MonitoringPlanUpdate,
    clinician_id: int = Depends(get_current_clinician),
):
    """Update an active monitoring plan for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    if not 1 <= plan_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Monitoring plan not found",
        )

    return update_monitoring_plan(
        patient_id=patient_id,
        clinician_id=clinician_id,
        plan_id=plan_id,
        payload=payload,
    )


@router.get(
    "/patients/{patient_id}/monitoring-plans",
    responses={
        401: {"description": "Invalid or expired authentication token"},
        404: {"description": "Patient not found"},
    },
)
def get_patient_monitoring_plan_history(
    patient_id: int,
    clinician_id: int = Depends(get_current_clinician),
):
    """Retrieve all monitoring plans for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    return fetch_monitoring_plan_history(
        patient_id=patient_id,
        clinician_id=clinician_id,
    )


@router.post(
    "/patients/{patient_id}/monitoring-plans/{plan_id}/schedules",
    status_code=201,
)
def create_patient_monitoring_schedule(
    patient_id: int,
    plan_id: int,
    payload: MonitoringScheduleCreate,
    clinician_id: int = Depends(get_current_clinician),
):
    """Create a monitoring schedule for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    if not 1 <= plan_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Monitoring plan not found",
        )

    return create_monitoring_schedule(
        patient_id,
        clinician_id,
        plan_id,
        payload,
    )


@router.patch(
    "/patients/{patient_id}/monitoring-plans/{plan_id}/schedules/{schedule_id}",
)
def update_patient_monitoring_schedule(
    patient_id: int,
    plan_id: int,
    schedule_id: int,
    payload: MonitoringScheduleUpdate,
    clinician_id: int = Depends(get_current_clinician),
):
    """Update a monitoring schedule for an assigned patient."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    if not 1 <= plan_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Monitoring plan not found",
        )

    if not 1 <= schedule_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Monitoring schedule not found",
        )

    return update_monitoring_schedule(
        patient_id,
        clinician_id,
        plan_id,
        schedule_id,
        payload,
    )


@router.get(
    "/patients/{patient_id}/monitoring-plans/{plan_id}/schedules",
)
def get_patient_monitoring_plan_schedules(
    patient_id: int,
    plan_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    clinician_id: int = Depends(get_current_clinician),
):
    """Retrieve all schedules associated with a monitoring plan."""

    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    if not 1 <= plan_id <= 9223372036854775807:
        raise HTTPException(
            status_code=404,
            detail="Monitoring plan not found",
        )

    schedules = fetch_monitoring_plan_schedules(
        patient_id,
        clinician_id,
        plan_id,
    )

    return schedules[offset:offset + limit]


@router.get("/patients/{patient_id}/monitoring-occurrences")
def get_patient_monitoring_occurrences(
    patient_id: int,
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    vital_type_id: int | None = Query(default=None, ge=1, le=9),
    status: Literal[
        "PENDING", "COMPLETED", "MISSED", "CANCELLED"
    ] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=2147483647),
    clinician_id: int = Depends(get_current_clinician),
):
    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(404, "Patient not found")

    return fetch_monitoring_occurrences(
        patient_id,
        from_date,
        to_date,
        vital_type_id,
        status,
        limit,
        offset,
        clinician_id=clinician_id,
    )


@router.get("/patients/{patient_id}/monitoring-adherence")
def get_patient_monitoring_adherence(
    patient_id: int,
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    vital_type_id: int | None = Query(default=None, ge=1, le=9),
    clinician_id: int = Depends(get_current_clinician),
):
    if not 1 <= patient_id <= 9223372036854775807:
        raise HTTPException(404, "Patient not found")

    return fetch_monitoring_adherence(
        patient_id,
        from_date,
        to_date,
        vital_type_id,
        clinician_id=clinician_id,
    )
