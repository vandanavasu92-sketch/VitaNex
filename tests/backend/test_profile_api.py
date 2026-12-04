"""Local profile integration test. No committed profile changes.
Baseline GET and rejected requests use the real API connection. Successful writes
use the real API DB login in a shared rollback transaction (only connection
lifetime is substituted); deferred constraints are explicitly checked.
Run from the VitaNex root with FastAPI/workers stopped, after the SQL patch.
"""
import os
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from getpass import getpass
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
P, C = '/patients/me', '/clinicians/me'


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def main():
    load_dotenv(ROOT / '.env')
    require(os.getenv('DB_NAME') == 'vitanex' and os.getenv('DB_HOST') in
            ('localhost', '127.0.0.1', '::1'), 'Refusing non-local/non-vitanex DB')
    print(f"LOCAL SYNTHETIC DB ONLY: {os.environ['DB_HOST']}:{os.environ['DB_PORT']}/vitanex")
    print('Stop FastAPI and workers; no concurrent database writers.')
    require(input('Type YES to continue: ') == 'YES', 'Cancelled')
    settings = dict(host=os.environ['DB_HOST'], port=os.environ['DB_PORT'], dbname='vitanex',
                    user=os.getenv('DB_ADMIN_USER', 'postgres'), password=getpass('Database admin password: '),
                    row_factory=dict_row, connect_timeout=10)
    from fastapi.testclient import TestClient
    from fastapi.encoders import jsonable_encoder
    from backend.main import app
    from backend.api import patients, clinicians
    from backend.auth import routes
    from backend.db.connection import get_api_connection
    import jwt

    def equal(a, b, label):
        require(jsonable_encoder(a) == jsonable_encoder(b), label + ': mismatch')

    def passed(label):
        print('PASS', label, flush=True)

    with psycopg.connect(**settings, autocommit=True) as admin, TestClient(app, client=('127.0.0.1', 50000)) as client:
        def one(sql, params=()):
            return admin.execute(sql, params).fetchone()

        def call(method, path, headers=None, expected=200, **kwargs):
            r = client.request(method, path, headers=headers or {}, **kwargs)
            # Do not print request payloads or error bodies containing passwords.
            require(r.status_code == expected, f'{method} {path}: expected {expected}, got {r.status_code}')
            return r.json()

        def login(email, password, role, ident, expected=200):
            b = call('POST', '/auth/login', expected=expected, json={'email':email,'password':password})
            if expected == 200:
                require(b['role'] == role and b[role.lower() + '_id'] == ident, 'Wrong login identity')
                return {'Authorization':'Bearer ' + b['access_token']}

        patient_sql = '''SELECT p.patient_id,p.first_name,p.last_name,p.email,p.clinician_id,
            p.date_of_birth,p.phone,p.account_status,p.created_at,c.first_name AS clinician_first_name,
            c.last_name AS clinician_last_name,c.specialty AS clinician_specialty
            FROM patient p JOIN clinician c ON c.clinician_id=p.clinician_id WHERE p.patient_id=%s'''
        clinician_sql = '''SELECT clinician_id,first_name,last_name,email,specialty,phone,account_status,created_at
            FROM clinician WHERE clinician_id=%s'''
        p = one(patient_sql,(1,)); require(p is not None, 'Patient 1 missing')
        pid, cid = p['patient_id'], p['clinician_id']
        c = one(clinician_sql,(cid,)); require(c is not None, 'Assigned clinician missing')
        account_sql = 'SELECT user_id,email,password_hash,role,patient_id,clinician_id,account_status FROM user_account WHERE patient_id=%s'
        before_account = one(account_sql,(pid,)); require(before_account and before_account['email']==p['email'], 'Original email mismatch')
        other = one('SELECT patient_id,email,phone FROM patient WHERE patient_id<>%s ORDER BY patient_id LIMIT 1',(pid,))
        require(other is not None, 'Need another patient')
        guards = admin.execute('''SELECT proname,prosecdef FROM pg_proc WHERE pronamespace='public'::regnamespace
            AND proname IN ('vitanex_account_email_guard','vitanex_profile_email_guard')''').fetchall()
        require(len(guards)==2 and all(g['prosecdef'] for g in guards), 'Apply 05_profile_email_guards.sql first')
        pw = getpass(f'PATIENT password ({p["email"]}): ')
        cpw = getpass(f'CLINICIAN password ({c["email"]}): ')
        ph=login(p['email'],pw,'PATIENT',pid); ch=login(c['email'],cpw,'CLINICIAN',cid)
        passed('real patient and clinician authentication')
        equal(call('GET',P,ph),p,'Patient profile'); equal(call('GET',C,ch),c,'Clinician profile')
        passed('both full profiles against PostgreSQL')
        call('GET','/clinicians/patients',ch)
        call('GET',f'/clinicians/patients/{pid}',ch)
        passed('existing clinician patient routes preserved')
        # Same assertions for both approved self-service roles.
        other_c = one('SELECT clinician_id,email,phone FROM clinician WHERE clinician_id<>%s ORDER BY clinician_id LIMIT 1',(cid,))
        require(other_c is not None, 'Need another clinician')
        c_account_sql = account_sql.replace('WHERE patient_id=%s','WHERE clinician_id=%s')
        c_account = one(c_account_sql,(cid,))
        require(c_account and c_account['email']==c['email'], 'Original clinician email mismatch')
        cases = [
            ('PATIENT', P, patients, pid, p, before_account, account_sql, patient_sql, other, pw, ph, ch, c['email']),
            ('CLINICIAN', C, clinicians, cid, c, c_account, c_account_sql, clinician_sql, other_c, cpw, ch, ph, p['email']),
        ]
        for role,path,module,ident,profile,account,asql,psql,foreign,password,headers,wrong,cross_email in cases:
            key = role.lower() + '_id'
            expired = jwt.encode({'sub':str(account['user_id']),'role':role,'exp':datetime.now(timezone.utc)-timedelta(minutes=1)},os.environ['JWT_SECRET_KEY'],algorithm='HS256')
            for method in ('GET','PATCH'):
                kw = {'json':{'phone':'123'}} if method=='PATCH' else {}
                for h in (None,wrong,{'Authorization':'Bearer invalid'},{'Authorization':'Bearer '+expired}):
                    call(method,path,h,401,**kw)
            protected = {key:foreign[key], 'first_name':'Changed','last_name':'Changed','account_status':'INACTIVE','created_at':'2020-01-01','role':'OTHER','password_hash':'invalid'}
            if role=='PATIENT': protected.update(clinician_id=cid,date_of_birth='1990-01-01')
            else: protected.update(specialty='Changed',patient_id=pid)
            for bad in [{},{'email':None},{'email':'not-email'},{'phone':'x'*31},{'current_password':'unused'}, *[{k:v,'phone':'123'} for k,v in protected.items()]]:
                call('PATCH',path,headers,422,json=bad)
            passed(role+' authentication, wrong role, input validation and protected fields')
            new_email=f'profile.{uuid4().hex}@example.com'
            with patch.dict(os.environ,{'VITANEX_LOCAL_EMAIL_CHANGE_DEMO':'false'}):
                call('PATCH',path,headers,403,json={'email':new_email,'current_password':password})
            equal(call('GET',path,headers),profile,'Disabled change leaves profile unchanged')
            passed(role+' email-change demo disabled')
            # Separate outer rollback transaction per role. Real API DB login;
            # only connection lifetime is substituted for fixture requests.
            with get_api_connection() as conn:
                with conn.transaction(force_rollback=True):
                    @contextmanager
                    def shared_connection():
                        with conn.transaction():
                            yield conn
                            conn.execute('RESET ROLE')
                    with patch.object(module,'get_api_connection',shared_connection), patch.object(routes,'get_api_connection',shared_connection), patch.dict(os.environ,{'VITANEX_LOCAL_EMAIL_CHANGE_DEMO':'true'}):
                        for wrong_password in (None,'deliberately-wrong-password'):
                            call('PATCH',path,headers,403,json={'email':new_email,'current_password':wrong_password})
                            equal(call('GET',path,headers),profile,'Wrong password leaves profile unchanged')
                        passed(role+' current password required')
                        for duplicate in (foreign['email'],cross_email):
                            call('PATCH',path,headers,409,json={'email':duplicate,'phone':'555-0101','current_password':password})
                            equal(call('GET',path,headers),profile,'Duplicate email rollback')
                        passed(role+' same-role and cross-role duplicates rejected atomically')
                        for phone in (' 555-0102 ',None,'   ','1'*30):
                            result=call('PATCH',path,headers,json={'phone':phone})
                            expected=dict(profile,phone=(phone.strip() or None) if phone is not None else None)
                            equal(result,expected,'Phone update'); equal(call('GET',path,headers),expected,'Phone reread')
                        passed(role+' phone normalization, NULL and length boundary')
                        expected=dict(profile,email=new_email,phone='555-0103')
                        equal(call('PATCH',path,headers,json={'email':new_email,'phone':'555-0103','current_password':password}),expected,'Combined update')
                        equal(call('GET',path,headers),expected,'Updated profile')
                        login(profile['email'],password,role,ident,401)
                        new_headers=login(new_email,password,role,ident)
                        equal(call('GET',path,new_headers),expected,'New login profile')
                        with conn.transaction():
                            conn.execute('SET LOCAL ROLE vitanex_auth')
                            equal(conn.execute(asql,(ident,)).fetchone(),dict(account,email=new_email),'Account sync and immutable account fields')
                            for email,wanted in ((new_email,account['user_id']),(profile['email'],None)):
                                row=conn.execute('SELECT public.vitanex_demo_verify_reset(%s,%s,%s,%s,%s,%s) AS uid',(role,ident,email,profile['first_name'],profile['last_name'],profile.get('date_of_birth'))).fetchone()
                                require(row['uid']==wanted,'Recovery email verification mismatch')
                            conn.execute('RESET ROLE')
                        passed(role+' email synchronization, new login, old login rejected, recovery lookup')
                        table=role.lower()  # constant from cases, never client input
                        def context():
                            conn.execute('SET LOCAL ROLE vitanex_'+table)
                            conn.execute("SELECT set_config('app.patient_id',%s,true), set_config('app.clinician_id',%s,true)",(str(ident) if role=='PATIENT' else '',str(ident) if role=='CLINICIAN' else ''))
                        with conn.transaction():
                            context()
                            require(conn.execute(f'SELECT {key} FROM public.{table} WHERE {key}=%s',(foreign[key],)).fetchone() is None,'Foreign profile visible')
                            require(conn.execute(f'UPDATE public.{table} SET phone=%s WHERE {key}=%s',('555-9999',foreign[key])).rowcount==0,'Foreign update succeeded')
                            conn.execute('RESET ROLE')
                        for column in ('first_name','last_name','account_status','created_at',key) + (('specialty',) if role=='CLINICIAN' else ('date_of_birth','clinician_id')):
                            try:
                                with conn.transaction():
                                    context()

                                    # Independently verify column-level permissions.
                                    privilege = conn.execute(
                                        """
                                        SELECT has_column_privilege(
                                            current_user, %s, %s, 'UPDATE'
                                        ) AS allowed
                                        """,
                                        (f'public.{table}', column)
                                    ).fetchone()

                                    require(
                                        not privilege['allowed'],
                                        'Unexpected UPDATE permission: ' + column
                                    )

                                    conn.execute(
                                        f'UPDATE public.{table} '
                                        f'SET {column}={column} WHERE {key}=%s',
                                        (ident,)
                                    )

                                raise AssertionError(
                                    'Protected DB update allowed: ' + column
                                )

                            except psycopg.errors.InsufficientPrivilege:
                                pass

                            except psycopg.errors.GeneratedAlways:
                                if column != key:
                                    raise
                        try:
                            with conn.transaction():
                                context()
                                conn.execute(f'UPDATE public.{table} SET email=%s WHERE {key}=%s',(f'mismatch.{uuid4().hex}@example.com',ident))
                                conn.execute('SET CONSTRAINTS ALL IMMEDIATE')
                            raise AssertionError('Unsynchronized email allowed')
                        except psycopg.errors.RaiseException:
                            pass
                        equal(call('GET',path,headers),expected,'Failed guard restored fixture')
                        passed(role+' direct RLS, protected columns and deferred email integrity')
            equal(one(psql,(ident,)),profile,'Original profile restored')
            equal(one(asql,(ident,)),account,'Original account restored')
            login(profile['email'],password,role,ident)
            passed(role+' fixture rolled back; original login works')
        equal(one(patient_sql,(pid,)),p,'Original patient restored')
        equal(one(clinician_sql,(cid,)),c,'Original clinician restored')
        equal(one('SELECT patient_id,email,phone FROM patient WHERE patient_id=%s',(other['patient_id'],)),other,'Other patient unchanged')
        equal(one('SELECT clinician_id,email,phone FROM clinician WHERE clinician_id=%s',(other_c['clinician_id'],)),other_c,'Other clinician unchanged')
        equal(call('GET',P,ph),p,'Final patient GET')
        equal(call('GET',C,ch),c,'Final clinician GET')
        call('GET','/clinicians/patients',ch)
        call('GET',f'/clinicians/patients/{pid}',ch)
        passed('both profiles and existing clinician routes restored; foreign profiles unchanged')
        print('SUMMARY: all executed profile checks passed. No fixture rows committed.')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(f'FAIL: {type(exc).__name__}: {exc}')
        sys.exit(1)
