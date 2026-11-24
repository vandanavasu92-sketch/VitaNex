import os

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.db.connection import get_api_connection

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_patient(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    unauthorized = HTTPException(
        status_code=401,
        detail="Invalid or expired authentication token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    try:
        payload = jwt.decode(
            credentials.credentials,
            os.environ["JWT_SECRET_KEY"],
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        if payload.get("role") != "PATIENT":
            raise unauthorized
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise unauthorized

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE vitanex_auth")
                cur.execute(
                    """
                    SELECT patient_id
                    FROM public.user_account
                    WHERE user_id = %s
                      AND role = 'PATIENT'
                      AND account_status = 'ACTIVE'
                      AND patient_id IS NOT NULL
                    """,
                    (user_id,),
                )
                account = cur.fetchone()

    if account is None:
        raise unauthorized
    return account["patient_id"]


def get_current_clinician(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    unauthorized = HTTPException(
        status_code=401,
        detail="Invalid or expired authentication token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise unauthorized

    try:
        payload = jwt.decode(
            credentials.credentials,
            os.environ["JWT_SECRET_KEY"],
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )

        if payload.get("role") != "CLINICIAN":
            raise unauthorized

        user_id = int(payload["sub"])

    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise unauthorized

    with get_api_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE vitanex_auth")

                cur.execute(
                    """
                    SELECT clinician_id
                    FROM public.user_account
                    WHERE user_id = %s
                      AND role = 'CLINICIAN'
                      AND account_status = 'ACTIVE'
                      AND clinician_id IS NOT NULL
                    """,
                    (user_id,),
                )

                account = cur.fetchone()

    if account is None:
        raise unauthorized

    return account["clinician_id"]
