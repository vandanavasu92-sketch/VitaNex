from fastapi import APIRouter, Depends, HTTPException, Request, Query, Path
from datetime import datetime
import os

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator
from psycopg import errors
from backend.auth.routes import password_hasher
from backend.auth.security import get_current_clinician
from backend.db.connection import get_api_connection
from backend.api.vitals import (
    encode_history_cursor,
    decode_history_cursor,
)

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
                    SELECT patient_id,
                           first_name,
                           last_name,
                           email,
                           clinician_id,
                           date_of_birth,
                           phone,
                           account_status,
                           created_at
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



# ============================================================
# Assigned Patient Vital Reading History and Details
# ============================================================

def require_assigned_patient(
    cur,
    patient_id: int,
    clinician_id: int,
) -> None:
    """Verify patient assignment within the clinician RLS context."""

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
            status_code=404,
            detail="Patient not found",
        )


@router.get("/patients/{patient_id}/vitals")
def get_assigned_patient_vitals(
    patient_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    cursor: str | None = Query(
        default=None,
        max_length=256,
    ),
    vital_type_id: int | None = Query(
        default=None,
        ge=1,
        le=9,
    ),
    recorded_from: datetime | None = Query(default=None),
    recorded_to: datetime | None = Query(default=None),
    clinician_id: int = Depends(get_current_clinician),
):
    """Return an assigned patient's vital history, newest first."""

    for name, value in (
        ("recorded_from", recorded_from),
        ("recorded_to", recorded_to),
    ):
        if value is not None and value.utcoffset() is None:
            raise HTTPException(
                status_code=422,
                detail=f"{name} must include a timezone",
            )

    if (
        recorded_from is not None
        and recorded_to is not None
        and recorded_from >= recorded_to
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                "recorded_from must be earlier "
                "than recorded_to"
            ),
        )

    conditions = ["vr.patient_id = %s"]
    params = [patient_id]

    if vital_type_id is not None:
        conditions.append("vr.vital_type_id = %s")
        params.append(vital_type_id)

    if recorded_from is not None:
        conditions.append("vr.recorded_at >= %s")
        params.append(recorded_from)

    if recorded_to is not None:
        conditions.append("vr.recorded_at < %s")
        params.append(recorded_to)

    if cursor is not None:
        cursor_time, cursor_id = decode_history_cursor(cursor)

        conditions.append(
            "(vr.recorded_at, vr.reading_id) < (%s, %s)"
        )

        params.extend([cursor_time, cursor_id])

    where_clause = " AND ".join(conditions)
    params.append(limit + 1)

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                require_assigned_patient(
                    cur,
                    patient_id,
                    clinician_id,
                )

                cur.execute(
                    f"""
                    SELECT
                        vr.reading_id,
                        vr.patient_id,
                        vr.vital_type_id,
                        vt.vital_name,
                        vt.canonical_unit,
                        vr.device_id,
                        vr.numeric_value,
                        vr.raw_value,
                        bp.systolic,
                        bp.diastolic,
                        st.total_steps,
                        st.completeness_status,
                        sl.duration_minutes,
                        vr.recorded_at,
                        vr.received_at,
                        vr.source,
                        vr.quality_status
                    FROM public.vital_reading AS vr
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = vr.vital_type_id
                    LEFT JOIN public.blood_pressure_detail AS bp
                        ON bp.reading_id = vr.reading_id
                    LEFT JOIN public.step_aggregate AS st
                        ON st.reading_id = vr.reading_id
                    LEFT JOIN public.sleep_session AS sl
                        ON sl.reading_id = vr.reading_id
                    WHERE {where_clause}
                    ORDER BY
                        vr.recorded_at DESC,
                        vr.reading_id DESC
                    LIMIT %s
                    """,
                    params,
                )

                rows = cur.fetchall()

    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = None

    if has_more:
        last = items[-1]

        next_cursor = encode_history_cursor(
            last["recorded_at"],
            last["reading_id"],
        )

    return {
        "items": items,
        "has_more": has_more,
        "next_cursor": next_cursor,
    }


@router.get("/patients/{patient_id}/vitals/{reading_id}")
def get_assigned_patient_vital_detail(
    patient_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    reading_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    clinician_id: int = Depends(get_current_clinician),
):
    """Return a reading and context for an assigned patient."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                require_assigned_patient(
                    cur,
                    patient_id,
                    clinician_id,
                )

                cur.execute(
                    """
                    SELECT
                        vr.reading_id,
                        vr.patient_id,
                        vr.vital_type_id,
                        vt.vital_name,
                        vt.canonical_unit,
                        vr.device_id,
                        vr.numeric_value,
                        vr.raw_value,
                        vr.original_unit,
                        vr.recorded_at,
                        vr.received_at,
                        vr.source,
                        vr.quality_status,
                        bp.systolic,
                        bp.diastolic,
                        st.activity_date,
                        st.total_steps,
                        st.completeness_status,
                        st.activity_type,
                        sl.sleep_start,
                        sl.sleep_end,
                        sl.duration_minutes,
                        sl.session_type,
                        sl.interruption_details
                    FROM public.vital_reading AS vr
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = vr.vital_type_id
                    LEFT JOIN public.blood_pressure_detail AS bp
                        ON bp.reading_id = vr.reading_id
                    LEFT JOIN public.step_aggregate AS st
                        ON st.reading_id = vr.reading_id
                    LEFT JOIN public.sleep_session AS sl
                        ON sl.reading_id = vr.reading_id
                    WHERE vr.patient_id = %s
                      AND vr.reading_id = %s
                    """,
                    (patient_id, reading_id),
                )

                reading = cur.fetchone()

                if reading is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Vital reading not found",
                    )

                cur.execute(
                    """
                    SELECT
                        context_type,
                        context_value
                    FROM public.reading_context
                    WHERE reading_id = %s
                    ORDER BY context_type
                    """,
                    (reading_id,),
                )

                reading["contexts"] = cur.fetchall()

    return reading


# ============================================================
# Assigned Patient Devices and Device Status History
# ============================================================


@router.get("/patients/{patient_id}/devices")
def get_assigned_patient_devices(
    patient_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    clinician_id: int = Depends(get_current_clinician),
):
    """Return registered devices for an assigned patient."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                require_assigned_patient(
                    cur,
                    patient_id,
                    clinician_id,
                )

                cur.execute(
                    """
                    SELECT
                        device_id,
                        patient_id,
                        device_type,
                        device_name,
                        device_identifier,
                        current_status,
                        battery_level,
                        last_sync_at,
                        sync_timeout_minutes,
                        registered_at
                    FROM public.device
                    WHERE patient_id = %s
                    ORDER BY device_id
                    """,
                    (patient_id,),
                )

                return cur.fetchall()


@router.get(
    "/patients/{patient_id}/devices/{device_id}/status-history"
)
def get_assigned_patient_device_status_history(
    patient_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    device_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
        le=9223372036854775807,
    ),
    clinician_id: int = Depends(get_current_clinician),
):
    """Return status history for an assigned patient's device."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                require_assigned_patient(
                    cur,
                    patient_id,
                    clinician_id,
                )

                # Verify that the device belongs to this patient.
                cur.execute(
                    """
                    SELECT device_id
                    FROM public.device
                    WHERE device_id = %s
                      AND patient_id = %s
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
                        h.device_event_id,
                        h.device_id,
                        h.event_type,
                        h.occurred_at,
                        h.received_at,
                        h.event_details
                    FROM public.device_status_history AS h
                    JOIN public.device AS d
                        ON d.device_id = h.device_id
                    WHERE h.device_id = %s
                      AND d.patient_id = %s
                    ORDER BY
                        h.occurred_at DESC,
                        h.device_event_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    (
                        device_id,
                        patient_id,
                        limit,
                        offset,
                    ),
                )

                return cur.fetchall()


# ============================================================
# Assigned Patient Monitoring Plans and Schedules
# ============================================================


@router.get("/patients/{patient_id}/monitoring-plans")
def get_assigned_patient_monitoring_plans(
    patient_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    clinician_id: int = Depends(get_current_clinician),
):
    """Return monitoring plans for an assigned patient."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                require_assigned_patient(
                    cur,
                    patient_id,
                    clinician_id,
                )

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
                    WHERE patient_id = %s
                    ORDER BY
                        CASE
                            WHEN status = 'ACTIVE' THEN 0
                            ELSE 1
                        END,
                        start_date DESC,
                        plan_id DESC
                    """,
                    (patient_id,),
                )

                return cur.fetchall()


@router.get(
    "/patients/{patient_id}/monitoring-plans/{plan_id}/schedules"
)
def get_assigned_patient_monitoring_schedules(
    patient_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    plan_id: int = Path(
        ge=1,
        le=9223372036854775807,
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
        le=9223372036854775807,
    ),
    clinician_id: int = Depends(get_current_clinician),
):
    """Return schedules belonging to an assigned patient's plan."""

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_clinician_context(cur, clinician_id)

                require_assigned_patient(
                    cur,
                    patient_id,
                    clinician_id,
                )

                # Verify that the monitoring plan belongs
                # to the requested patient.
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
                        p.patient_id,
                        p.status AS plan_status,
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
                        s.device_id,
                        s.schedule_status
                    FROM public.monitoring_schedule AS s
                    JOIN public.monitoring_plan AS p
                        ON p.plan_id = s.plan_id
                    JOIN public.vital_type AS vt
                        ON vt.vital_type_id = s.vital_type_id
                    WHERE s.plan_id = %s
                      AND p.patient_id = %s
                    ORDER BY s.schedule_id
                    LIMIT %s OFFSET %s
                    """,
                    (
                        plan_id,
                        patient_id,
                        limit,
                        offset,
                    ),
                )

                return cur.fetchall()
