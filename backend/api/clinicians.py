from fastapi import APIRouter, Depends, HTTPException, Request
import os

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator
from psycopg import errors
from backend.auth.routes import password_hasher
from backend.auth.security import get_current_clinician
from backend.db.connection import get_api_connection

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
