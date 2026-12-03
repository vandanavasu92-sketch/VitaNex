"""VitaNex Member 1 authentication regression, local synthetic DB only.
Run from project root with FastAPI and workers stopped. Successful writes use
real API credentials in an outer rollback transaction; sequences may advance.
"""
import os
import sys
from contextlib import contextmanager, ExitStack
from datetime import date, timedelta
from getpass import getpass
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    load_dotenv(ROOT / '.env')
    require(os.getenv('DB_NAME') == 'vitanex' and os.getenv('DB_HOST') in
            ('localhost', '127.0.0.1', '::1'), 'Refusing non-local/non-vitanex DB')
    print(f"LOCAL SYNTHETIC DB ONLY: {os.environ['DB_HOST']}:{os.environ['DB_PORT']}/vitanex")
    print('Stop FastAPI and workers; no concurrent database writers.')
    require(input('Type YES to continue: ') == 'YES', 'Cancelled')
    settings = dict(host=os.environ['DB_HOST'], port=os.environ['DB_PORT'],
                    dbname='vitanex', user=os.getenv('DB_ADMIN_USER', 'postgres'),
                    password=getpass('Database admin password: '), row_factory=dict_row,
                    connect_timeout=10)
    from fastapi.testclient import TestClient
    from fastapi.encoders import jsonable_encoder
    from backend.main import app
    from backend.auth import routes, security
    from backend.api import patients, clinicians
    from backend.db.connection import get_api_connection

    def equal(a, b, label):
        require(jsonable_encoder(a) == jsonable_encoder(b), label + ': mismatch')

    def passed(label):
        print('PASS', label, flush=True)

    with psycopg.connect(**settings, autocommit=True) as admin, TestClient(app, client=('127.0.0.1', 50000)) as client:
        def one(sql, args=()):
            return admin.execute(sql, args).fetchone()

        def call(method, path, expected=200, headers=None, **kw):
            r = client.request(method, path, headers=headers or {}, **kw)
            require(r.status_code == expected, f'{method} {path}: expected {expected}, got {r.status_code}')
            return r.json()

        def login(email, password, role, ident, expected=200):
            b = call('POST', '/auth/login', expected, json={'email': email, 'password': password})
            if expected == 200:
                require(b['role'] == role and b[role.lower()+'_id'] == ident and b['token_type'] == 'bearer', 'Wrong login identity')
                return {'Authorization': 'Bearer ' + b['access_token']}

        p = one('SELECT * FROM public.patient WHERE patient_id=1')
        require(p is not None, 'Patient 1 missing')
        c = one('SELECT * FROM public.clinician WHERE clinician_id=%s', (p['clinician_id'],))
        require(c is not None, 'Assigned clinician missing')
        cases = [('PATIENT', p), ('CLINICIAN', c)]
        originals = {}
        passwords = {}
        for role, profile in cases:
            key = role.lower() + '_id'
            a = one('SELECT * FROM public.user_account WHERE role=%s AND '+key+'=%s', (role, profile[key]))
            require(a and a['email'] == profile['email'] and a['account_status'] == 'ACTIVE' and profile['account_status'] == 'ACTIVE', 'Missing/inconsistent active account')
            originals[role] = a
            passwords[role] = getpass(f'{role} password ({profile["email"]}): ')
            h = login(profile['email'], passwords[role], role, profile[key])
            call('GET', '/'+role.lower()+'s/me', headers=h)
            login(profile['email'], passwords[role]+'-wrong', role, profile[key], 401)
        call('POST', '/auth/login', 401, json={'email':f'unknown.{uuid4().hex}@example.com','password':'Wrong123!'})
        call('POST', '/auth/login', 422, json={'email':'invalid','password':'Wrong123!'})
        passed('real login, profile access, wrong passwords and invalid/unknown emails')

        email = f'auth.regression.{uuid4().hex}@example.com'
        reg_password = 'Test-' + uuid4().hex
        registration = dict(first_name='  Auth  ', last_name='  Regression  ', date_of_birth='1990-01-01', email=email, phone=' 555-0100 ', password=reg_password, confirm_password=reg_password)
        reg_path = '/auth/register/patient'
        reset_path = '/auth/forgot-password/reset'
        for changes in ({'first_name':' '}, {'last_name':' '}, {'date_of_birth':str(date.today()+timedelta(days=1))}, {'email':'bad'}, {'password':'short','confirm_password':'short'}, {'confirm_password':'different'}, {'phone':'x'*31}):
            call('POST', reg_path, 422, json=dict(registration, **changes))
        passed('registration validation')
        expected_clinician = one("""SELECT c.clinician_id FROM public.clinician c
            LEFT JOIN public.patient p ON p.clinician_id=c.clinician_id
            WHERE c.account_status='ACTIVE' GROUP BY c.clinician_id
            ORDER BY COUNT(p.patient_id), c.clinician_id LIMIT 1""")
        require(expected_clinician is not None, 'No active clinician for test')
        counts_sql = 'SELECT (SELECT count(*) FROM public.patient) AS patients, (SELECT count(*) FROM public.user_account) AS accounts'
        counts_before = one(counts_sql)

        def reset_payload(role, profile, new_password):
            return dict(account_type=role, account_id=profile[role.lower()+'_id'],
                        email=profile['email'], first_name=profile['first_name'], last_name=profile['last_name'],
                        date_of_birth=jsonable_encoder(profile.get('date_of_birth')),
                        new_password=new_password, confirm_password=new_password)

        # Disabled demo must reject even valid details, without changing accounts.
        with patch.dict(os.environ, {'VITANEX_LOCAL_RESET_DEMO':'false'}):
            for role, profile in cases:
                call('POST', reset_path, 403, json=reset_payload(role, profile, 'Disabled-'+uuid4().hex))
        passed('password reset demo disabled for both roles')

        with get_api_connection() as conn:
            target = conn.execute('SELECT current_database() AS db, session_user AS usr').fetchone()
            require(target['db'] == 'vitanex' and target['usr'] == os.environ['DB_API_USER'], 'Unexpected API database/login')
            conn.rollback()
            with conn.transaction(force_rollback=True):
                @contextmanager
                def shared_connection():
                    with conn.transaction():
                        yield conn
                        conn.execute('RESET ROLE')
                with ExitStack() as stack:
                    for module in (routes, security, patients, clinicians):
                        stack.enter_context(patch.object(module, 'get_api_connection', shared_connection))
                    stack.enter_context(patch.dict(os.environ, {'VITANEX_LOCAL_RESET_DEMO':'true'}))
                    def account_by_email(addr):
                        with conn.transaction():
                            conn.execute('SET LOCAL ROLE vitanex_auth')
                            result = conn.execute('SELECT * FROM public.user_account WHERE email=%s', (addr,)).fetchone()
                            conn.execute('RESET ROLE')
                            return result
                    b = call('POST', reg_path, 201, json=registration)
                    new_id = b['patient_id']
                    require(b['clinician_id'] == expected_clinician['clinician_id'], 'Least-loaded clinician assignment mismatch')
                    a = account_by_email(email)
                    require(a and a['patient_id'] == new_id and a['clinician_id'] is None and a['role']=='PATIENT' and a['account_status']=='ACTIVE', 'Registration account mismatch')
                    require(a['password_hash'].startswith('$argon2') and routes.password_hasher.verify(reg_password, a['password_hash']), 'Registration password hash mismatch')
                    h = login(email, reg_password, 'PATIENT', new_id)
                    profile = call('GET', '/patients/me', headers=h)
                    for k,v in dict(patient_id=new_id, clinician_id=b['clinician_id'], first_name='Auth', last_name='Regression', date_of_birth='1990-01-01', email=email, phone='555-0100', account_status='ACTIVE').items():
                        equal(profile[k], v, 'Registration '+k)
                    passed('registration, least-loaded clinician assignment, Argon2 and new patient login/profile')
                    for duplicate in (email, p['email'], c['email']):
                        before = account_by_email(duplicate)
                        call('POST', reg_path, 409, json=dict(registration,email=duplicate))
                        equal(account_by_email(duplicate), before, 'Duplicate registration account unchanged')
                    passed('duplicate registration rejected for new, existing patient and clinician emails')
                    for role, profile in cases:
                        key = role.lower()+'_id'
                        ident = profile[key]
                        original = originals[role]
                        new_password = 'Reset-'+uuid4().hex
                        payload = reset_payload(role, profile, new_password)
                        for changes in ({'confirm_password':'different'}, {'new_password':'short','confirm_password':'short'}, {'first_name':' '}, {'account_id':0}, {'email':'bad'}, *([{'date_of_birth':None}] if role=='PATIENT' else [])):
                            call('POST', reset_path, 422, json=dict(payload, **changes))
                        invalid = [{'email':f'wrong.{uuid4().hex}@example.com'}, {'first_name':profile['first_name']+'-wrong'}, {'last_name':profile['last_name']+'-wrong'}, {'account_id':9223372036854775807}, {'account_type':'CLINICIAN' if role=='PATIENT' else 'PATIENT'}]
                        if role=='PATIENT':
                            invalid.append({'date_of_birth':str(profile['date_of_birth']+timedelta(days=1))})
                        for changes in invalid:
                            # A clinician-to-patient role mismatch also needs a DOB to reach identity validation.
                            bad = dict(payload, **changes)
                            if bad['account_type']=='PATIENT' and bad['date_of_birth'] is None:
                                bad['date_of_birth']='1990-01-01'
                            call('POST', reset_path, 400, json=bad)
                        equal(account_by_email(profile['email']), original, role+' failed resets leave account unchanged')
                        login(profile['email'],passwords[role],role,ident)
                        passed(role+' reset input and identity verification')
                        call('POST', reset_path, json=payload)
                        changed = account_by_email(profile['email'])
                        require(changed['password_hash'] != original['password_hash'] and routes.password_hasher.verify(new_password,changed['password_hash']), role+' reset hash incorrect')
                        equal({k:v for k,v in changed.items() if k!='password_hash'}, {k:v for k,v in original.items() if k!='password_hash'}, role+' account fields unchanged')
                        login(profile['email'],passwords[role],role,ident,401)
                        h=login(profile['email'],new_password,role,ident)
                        call('GET','/'+role.lower()+'s/me',headers=h)
                        passed(role+' password reset, old password rejected, new login works')
                    # Check constraints before forcing rollback; no fixture writes committed.
                    conn.execute('SET CONSTRAINTS ALL IMMEDIATE')
        equal(one(counts_sql), counts_before, 'Registration row counts restored')
        require(one('SELECT patient_id FROM public.patient WHERE email=%s',(email,)) is None, 'Registration profile leaked')
        require(one('SELECT user_id FROM public.user_account WHERE email=%s',(email,)) is None, 'Registration account leaked')
        for role, profile in cases:
            key=role.lower()+'_id'
            equal(one('SELECT * FROM public.'+role.lower()+' WHERE '+key+'=%s',(profile[key],)),profile,role+' original profile restored')
            equal(one('SELECT * FROM public.user_account WHERE user_id=%s',(originals[role]['user_id'],)), originals[role],role+' original account restored')
            login(profile['email'],passwords[role],role,profile[key])
        passed('all fixture rows rolled back; both original passwords and profiles restored')
        print('SUMMARY: all executed authentication regression checks passed. No fixture rows committed. Sequences may advance.')
        print('NOTE: reset is the existing local demo endpoint, not production email verification.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Do not dump SQL parameters, request payloads or passwords.
        print(f'FAIL: {type(exc).__name__}: {exc}' if isinstance(exc, AssertionError) else f'FAIL: {type(exc).__name__}; inspect the local traceback if needed.')
        sys.exit(1)
