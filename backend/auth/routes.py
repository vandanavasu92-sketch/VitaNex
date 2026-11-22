import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr
from pwdlib import PasswordHash

from backend.db.connection import get_api_connection

router = APIRouter(prefix="/auth", tags=["Authentication"])
password_hasher = PasswordHash.recommended()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


@router.post("/login")
def patient_login(credentials: LoginRequest):
    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE vitanex_auth")

                cursor.execute(
                    """
                    SELECT user_id, patient_id, password_hash,
                        role, account_status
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
    stored_hash = account["password_hash"]
    role = account["role"]
    account_status = account["account_status"]
    if role != "PATIENT" or account_status != "ACTIVE":
        raise invalid_login
    if patient_id is None or not stored_hash or not stored_hash.startswith("$argon2"):
        raise invalid_login

    try:
        valid_password = password_hasher.verify(credentials.password, stored_hash)
    except Exception as exc:
        raise invalid_login from exc

    if not valid_password:
        raise invalid_login

    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=int(os.environ["JWT_EXPIRE_MINUTES"])
    )
    token = jwt.encode(
        {"sub": str(user_id), "role": "PATIENT", "exp": expires_at},
        os.environ["JWT_SECRET_KEY"],
        algorithm=os.environ["JWT_ALGORITHM"],
    )
    return {"access_token": token, "token_type": "bearer", "patient_id": patient_id}
