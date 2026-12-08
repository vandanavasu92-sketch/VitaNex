
import os
from datetime import datetime, timedelta, timezone,date

import jwt
from fastapi import APIRouter, HTTPException, status,Request
from pydantic import BaseModel, EmailStr,Field
from pwdlib import PasswordHash
from psycopg import errors
import hashlib
import hmac
from typing import Literal


from backend.db.connection import get_api_connection
from backend.auth.rate_limit import check_auth_limit

router = APIRouter(prefix="/auth", tags=["Authentication"])
password_hasher = PasswordHash.recommended()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


@router.post("/login")
def login(credentials: LoginRequest, request: Request):
    check_auth_limit(request, "login")
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE vitanex_auth")
                cursor.execute(
                    """
                    SELECT user_id, patient_id, clinician_id,
                           password_hash, role, account_status
                    FROM public.user_account
                    WHERE email = %s
                    """,
                    (str(credentials.email),),
                )
                account = cursor.fetchone()

    invalid_login = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if account is None:
        raise invalid_login

    user_id = account["user_id"]
    patient_id = account["patient_id"]
    clinician_id = account["clinician_id"]
    stored_hash = account["password_hash"]
    role = account["role"]
    account_status = account["account_status"]

    if role not in ("PATIENT", "CLINICIAN"):
        raise invalid_login

    if account_status != "ACTIVE":
        raise invalid_login

    if role == "PATIENT" and patient_id is None:
        raise invalid_login

    if role == "CLINICIAN" and clinician_id is None:
        raise invalid_login

    if not stored_hash or not stored_hash.startswith("$argon2"):
        raise invalid_login

    try:
        valid_password = password_hasher.verify(
            credentials.password, stored_hash
        )
    except Exception as exc:
        raise invalid_login from exc

    if not valid_password:
        raise invalid_login

    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=int(os.environ["JWT_EXPIRE_MINUTES"])
    )

    token = jwt.encode(
        {
            "sub": str(user_id),
            "role": role,
            "exp": expires_at,
        },
        os.environ["JWT_SECRET_KEY"],
        algorithm=os.environ["JWT_ALGORITHM"],
    )

    response = {
        "access_token": token,
        "token_type": "bearer",
        "role": role,
    }

    if role == "PATIENT":
        response["patient_id"] = patient_id
    else:
        response["clinician_id"] = clinician_id

    return response

# ============================================================
# PATIENT REGISTRATION
# POST /auth/register/patient
# ============================================================

class PatientRegistrationRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    date_of_birth: date
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str


@router.post("/register/patient", status_code=201)
def register_patient(data: PatientRegistrationRequest, request: Request):
    check_auth_limit(request, "registration")

    # 1. Validate patient name
    first_name = data.first_name.strip()
    last_name = data.last_name.strip()

    if not first_name or not last_name:
        raise HTTPException(
            status_code=422,
            detail="First name and last name are required"
        )

    # 2. Validate date of birth
    if data.date_of_birth > date.today():
        raise HTTPException(
            status_code=422,
            detail="Date of birth cannot be in the future"
        )

    # 3. Confirm passwords match
    if data.password != data.confirm_password:
        raise HTTPException(
            status_code=422,
            detail="Passwords do not match"
        )

    # 4. Hash password using existing Argon2 hasher
    password_hash = password_hasher.hash(data.password)

    # 5. Register patient using PostgreSQL function
    try:
        with get_api_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cursor:

                    cursor.execute(
                        "SET LOCAL ROLE vitanex_auth"
                    )

                    cursor.execute(
                        """
                        SELECT registered_patient_id,
                               assigned_clinician_id
                        FROM public.register_vitanex_patient(
                            %s, %s, %s, %s, %s, %s
                        )
                        """,
                        (
                            first_name,
                            last_name,
                            data.date_of_birth,
                            str(data.email).strip().lower(),
                            data.phone,
                            password_hash
                        )
                    )

                    result = cursor.fetchone()

    # 6. Handle duplicate email
    except errors.UniqueViolation:
        raise HTTPException(
            status_code=409,
            detail="Email is already registered"
        )

    # 7. Handle database function errors
    except errors.RaiseException as exc:

        message = exc.diag.message_primary or ""

        if message == "Email is already registered":
            raise HTTPException(
                status_code=409,
                detail=message
            )

        if message == "No active clinician available":
            raise HTTPException(
                status_code=503,
                detail="Registration temporarily unavailable"
            )

        if message == "Invalid registration details":
            raise HTTPException(
                status_code=422,
                detail=message
            )

        raise

    # 8. Return registration result
    return {
        "message": "Patient registered successfully",
        "patient_id": result["registered_patient_id"],
        "clinician_id": result["assigned_clinician_id"]
    }




# ============================================================
# FORGOT PASSWORD - LOCAL DEMO ONLY
# ============================================================

class ForgotPasswordResetRequest(BaseModel):
    account_type: Literal["PATIENT", "CLINICIAN"]
    account_id: int = Field(gt=0)
    email: EmailStr
    first_name: str
    last_name: str
    date_of_birth: date | None = None
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str



@router.post("/forgot-password/reset")
def forgot_password_reset(
    data: ForgotPasswordResetRequest,
    request: Request
):
    # Local synthetic-data demonstration only.
    if (
        os.getenv("VITANEX_LOCAL_RESET_DEMO") != "true"
        or request.client is None
        or request.client.host not in ("127.0.0.1", "::1")
    ):
        raise HTTPException(
            status_code=403,
            detail="Demo password reset is disabled"
        )

    if data.new_password != data.confirm_password:
        raise HTTPException(
            status_code=422,
            detail="Passwords do not match"
        )

    if data.account_type == "PATIENT" and data.date_of_birth is None:
        raise HTTPException(
            status_code=422,
            detail="Date of birth is required"
        )

    if not data.first_name.strip() or not data.last_name.strip():
        raise HTTPException(
            status_code=422,
            detail="First and last names are required"
        )

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE vitanex_auth")

                cursor.execute(
                    """
                    SELECT public.vitanex_demo_verify_reset(
                        %s, %s, %s, %s, %s, %s
                    ) AS user_id
                    """,
                    (
                        data.account_type,
                        data.account_id,
                        str(data.email).strip().lower(),
                        data.first_name.strip(),
                        data.last_name.strip(),
                        data.date_of_birth
                    )
                )

                result = cursor.fetchone()
                user_id = result["user_id"] if result else None

                if user_id is None:
                    raise HTTPException(
                        status_code=400,
                        detail="Account details could not be verified"
                    )

                new_hash = password_hasher.hash(data.new_password)

                cursor.execute(
                    """
                    UPDATE public.user_account
                    SET password_hash = %s
                    WHERE user_id = %s
                      AND account_status = 'ACTIVE'
                    """,
                    (new_hash, user_id)
                )

                if cursor.rowcount != 1:
                    raise HTTPException(
                        status_code=400,
                        detail="Account details could not be verified"
                    )

    return {"message": "Password reset successfully"}



