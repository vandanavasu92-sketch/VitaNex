import os
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from backend.db.connection import get_api_connection

_bearer = HTTPBearer(auto_error=False)

def get_current_actor(credentials: HTTPAuthorizationCredentials = Depends(_bearer)) -> dict:
    unauthorized = HTTPException(401, 'Invalid or expired authentication token', headers={'WWW-Authenticate': 'Bearer'})
    if credentials is None:
        raise unauthorized
    try:
        payload = jwt.decode(credentials.credentials, os.environ['JWT_SECRET_KEY'], algorithms=['HS256'], options={'require': ['sub', 'exp']})
        user_id = int(payload['sub'])
        token_role = payload.get('role')
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError):
        raise unauthorized
    if token_role not in ('PATIENT', 'CLINICIAN'):
        raise unauthorized
    with get_api_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute('SET LOCAL ROLE vitanex_auth')
        cur.execute(
            """SELECT role, patient_id, clinician_id FROM user_account
               WHERE user_id=%s AND role=%s AND account_status='ACTIVE'""", (user_id, token_role)
        )
        row = cur.fetchone()
    if row is None or (token_role == 'PATIENT' and row['patient_id'] is None) or (token_role == 'CLINICIAN' and row['clinician_id'] is None):
        raise unauthorized
    return {'role': token_role, 'patient_id': row['patient_id'], 'clinician_id': row['clinician_id']}
