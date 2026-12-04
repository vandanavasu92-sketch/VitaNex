from fastapi import APIRouter, Depends, HTTPException, Request

from backend.auth.security import get_current_patient
from backend.db.connection import get_api_connection
from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator
from psycopg import errors
from backend.auth.routes import password_hasher
import os



router = APIRouter(prefix="/patients", tags=["Patients"])



class PatientProfileUpdate(BaseModel):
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
def set_patient_context(cur, patient_id):
    cur.execute("SET LOCAL ROLE vitanex_patient")

    cur.execute(
        "SELECT set_config('app.patient_id', %s, true)",
        (str(patient_id),)
    )

    cur.execute(
        "SELECT set_config('app.clinician_id', '', true)"
    )


def read_profile(cur, patient_id):
    cur.execute(
        """
        SELECT
            p.patient_id,
            p.first_name,
            p.last_name,
            p.email,
            p.clinician_id,
            p.date_of_birth,
            p.phone,
            p.account_status,
            p.created_at,
            c.first_name AS clinician_first_name,
            c.last_name AS clinician_last_name,
            c.specialty AS clinician_specialty
        FROM public.patient p
        JOIN public.clinician c
            ON c.clinician_id = p.clinician_id
        WHERE p.patient_id = %s
        """,
        (patient_id,)
    )

    row = cur.fetchone()

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Patient profile not found"
        )

    return row
@router.get("/me")
def get_my_profile(
    patient_id: int = Depends(get_current_patient)
):
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                set_patient_context(cur, patient_id)
                return read_profile(cur, patient_id)
@router.patch("/me")
def update_my_profile(
    data: PatientProfileUpdate,
    request: Request,
    patient_id: int = Depends(get_current_patient)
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
                        WHERE patient_id = %s
                          AND role = 'PATIENT'
                          AND account_status = 'ACTIVE'
                        FOR UPDATE
                        """,
                        (patient_id,)
                    )

                    account = cur.fetchone()

                    if account is None:
                        raise HTTPException(
                            401, "Invalid or inactive account"
                        )

                    # Switch to patient role and enforce RLS.
                    set_patient_context(cur, patient_id)

                    old = read_profile(cur, patient_id)

                    if old["account_status"] != "ACTIVE":
                        raise HTTPException(
                            403, "Inactive patient profile"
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
                            UPDATE public.patient
                            SET email = %s
                            WHERE patient_id = %s
                            """,
                            (email, patient_id)
                        )

                        if cur.rowcount != 1:
                            raise HTTPException(
                                404, "Patient profile not found"
                            )

                    # Update phone if supplied.
                    if "phone" in fields:

                        cur.execute(
                            """
                            UPDATE public.patient
                            SET phone = %s
                            WHERE patient_id = %s
                            """,
                            (data.phone, patient_id)
                        )

                        if cur.rowcount != 1:
                            raise HTTPException(
                                404, "Patient profile not found"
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
                              AND patient_id = %s
                              AND role = 'PATIENT'
                              AND account_status = 'ACTIVE'
                            """,
                            (
                                email,
                                account["user_id"],
                                patient_id
                            )
                        )

                        if cur.rowcount != 1:
                            raise HTTPException(
                                409, "Login account update failed"
                            )

                        cur.execute(
                            "SET CONSTRAINTS ALL IMMEDIATE"
                        )

                    set_patient_context(cur, patient_id)

                    return read_profile(cur, patient_id)

    except errors.UniqueViolation as exc:
        raise HTTPException(
            409, "Email is already registered"
        ) from exc