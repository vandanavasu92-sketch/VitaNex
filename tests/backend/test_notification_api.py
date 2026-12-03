"""Local notification regression: real authentication, API, SQL and RLS.
Run from VitaNex root, with server/workers stopped. No committed changes.
Deterministic fixtures use an admin transaction with endpoint role switching;
real-connection baseline and existing SENT write tests use the API login.
Identity sequences may advance. Never use production data.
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
SHARED = '/notifications'
PATIENT = '/my/notifications'
FAILS = []
PASSES = []


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def check(label, fn):
    try:
        fn()
    except Exception as exc:
        FAILS.append(label)
        print(f'FAIL {label}: {type(exc).__name__}: {exc}', flush=True)
    else:
        PASSES.append(label)
        print('PASS', label, flush=True)


def main():
    require((ROOT / 'backend/api/clinical_workflows.py').is_file(), 'Run from VitaNex root')
    load_dotenv(ROOT / '.env')
    require(os.getenv('DB_NAME') == 'vitanex' and os.getenv('DB_HOST') in
            ('localhost', '127.0.0.1', '::1'), 'Local synthetic vitanex only')
    print('Stop FastAPI and all workers. Use only your local synthetic database.')
    require(input('Type YES to continue: ') == 'YES', 'Cancelled')
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.api import clinical_workflows as workflow, dashboard
    from backend.db.connection import get_api_connection
    import jwt

    settings = dict(host=os.environ['DB_HOST'], port=os.environ['DB_PORT'],
                    dbname='vitanex', user=os.getenv('DB_ADMIN_USER', 'postgres'),
                    password=getpass('Database admin password: '), row_factory=dict_row,
                    connect_timeout=10)
    with psycopg.connect(**settings, autocommit=True) as db, TestClient(app) as client:
        def rows(sql, args=()):
            return db.execute(sql, args).fetchall()

        def one(sql, args=()):
            return db.execute(sql, args).fetchone()

        def call(method, path, headers=None, expected=200, **kwargs):
            r = client.request(method, path, headers=headers or {}, **kwargs)
            require(r.status_code == expected, f'{method} {path}: expected {expected}, got {r.status_code}')
            return r.json()

        p = one('SELECT patient_id, clinician_id, email FROM patient WHERE patient_id=1')
        require(p is not None, 'Patient 1 missing')
        pid, cid = p['patient_id'], p['clinician_id']
        c = one('SELECT email FROM clinician WHERE clinician_id=%s', (cid,))
        other = one('SELECT patient_id, clinician_id FROM patient WHERE clinician_id<>%s ORDER BY patient_id LIMIT 1', (cid,))
        require(c and other, 'Need another patient assigned to a different clinician')
        op, oc = other['patient_id'], other['clinician_id']

        def login(email, role, ident):
            b = call('POST', '/auth/login', json={'email': email, 'password': getpass(f'{role} password ({email}): ')})
            require(b['role'] == role and b[role.lower()+'_id'] == ident, 'Unexpected login identity')
            return {'Authorization': 'Bearer '+b['access_token']}

        ph, ch = login(p['email'], 'PATIENT', pid), login(c['email'], 'CLINICIAN', cid)
        print('PASS real patient and clinician authentication')
        roles = [('PATIENT', pid, ph, 'recipient_patient_id', (SHARED, PATIENT)),
                 ('CLINICIAN', cid, ch, 'recipient_clinician_id', (SHARED,))]
        with get_api_connection() as conn:
            require(conn.execute('SELECT current_database() AS db').fetchone()['db']=='vitanex', 'Wrong API database')
            conn.rollback()
            for role, ident, _, _, _ in roles:
                with conn.transaction(force_rollback=True):
                    conn.execute('SET LOCAL ROLE vitanex_'+role.lower())
                    info = conn.execute('SELECT current_user AS u, rolbypassrls, rolsuper FROM pg_roles WHERE rolname=current_user').fetchone()
                    require(info['u']=='vitanex_'+role.lower() and not info['rolbypassrls'] and not info['rolsuper'], 'Unsafe endpoint role')
                    require(conn.execute("SELECT row_security_active('public.notification') AS active").fetchone()['active'], 'Notification RLS not active')
        print('PASS actual API connection and restricted roles')

        def normalize(row):
            return {k: datetime.fromisoformat(v.replace('Z','+00:00')) if k in ('created_at','sent_at','read_at') and isinstance(v,str) else v for k,v in row.items()}

        def expected_rows(role, ident, col, unread=False, limit=100, offset=0):
            # Patient name must be NULL when associated patient is outside clinician's current scope.
            extra = ", n.patient_id, CASE WHEN p.clinician_id=%s THEN p.first_name || ' ' || p.last_name END AS patient_name" if role=='CLINICIAN' else ''
            args = ((ident,) if role=='CLINICIAN' else ()) + (ident, unread, limit, offset)
            return rows(f'''SELECT n.notification_id,n.notification_type,n.priority,n.title,n.message,
                n.status,n.created_at,n.sent_at,n.read_at {extra}
                FROM notification n LEFT JOIN patient p ON p.patient_id=n.patient_id
                WHERE n.{col}=%s AND n.status IN ('SENT','READ') AND (NOT %s OR n.status='SENT')
                ORDER BY n.sent_at DESC NULLS LAST,n.notification_id DESC LIMIT %s OFFSET %s''', args)

        def listing(role, ident, h, col, path, unread=False, limit=100, offset=0):
            params = {'unread_only': str(unread).lower(), 'limit': limit}
            if path==SHARED: params['offset']=offset
            actual = call('GET', path, h, params=params)
            expected = expected_rows(role,ident,col,unread,limit,offset)
            require(isinstance(actual,list), 'Expected list response')
            require([normalize(x) for x in actual]==expected, 'Rows, fields, order or recipient scope differ from PostgreSQL')
            return actual

        def counts(role, ident, h, col):
            n=one(f"SELECT count(*) AS n FROM notification WHERE {col}=%s AND status='SENT'",(ident,))['n']
            b=call('GET','/patients/me/dashboard' if role=='PATIENT' else '/clinicians/me/dashboard',h)
            actual=b['notifications']['unread_count'] if role=='PATIENT' else b['todays_actions']['unread_notifications']
            require(actual==n,'Dashboard unread count differs from DB')
            return n

        for path in (SHARED,PATIENT):
            for method, target in [('GET',path),('PATCH',path+'/1/read')]:
                for label,h in [('missing',{}),('invalid',{'Authorization':'Bearer invalid'})]:
                    check(f'{method} {target} {label} token',lambda:call(method,target,h,401))
                expired=jwt.encode({'sub':'1','role':'PATIENT','exp':datetime.now(timezone.utc)-timedelta(minutes=1)},os.environ['JWT_SECRET_KEY'],algorithm='HS256')
                check(f'{method} {target} expired token',lambda:call(method,target,{'Authorization':'Bearer '+expired},401))
        check('clinician denied patient list',lambda:call('GET',PATIENT,ch,401))
        check('clinician denied patient mark-read',lambda:call('PATCH',PATIENT+'/1/read',ch,401))
        for role,ident,h,col,paths in roles:
            for path in paths:
                for params in ({'limit':0},{'limit':501},{'limit':'bad'},{'unread_only':'bad'}):
                    check(f'{role} {path} invalid {params}',lambda:call('GET',path,h,422,params=params))
                check(f'{role} {path} invalid notification ID',lambda:call('PATCH',path+'/bad/read',h,422))
                for unread in (False,True):
                    check(f'{role} {path} real list unread={unread}',lambda:listing(role,ident,h,col,path,unread))
            check(f'{role} invalid offset',lambda:call('GET',SHARED,h,422,params={'offset':-1}))
            check(f'{role} real pagination',lambda:listing(role,ident,h,col,SHARED,limit=2,offset=1))
            check(f'{role} real dashboard count',lambda:counts(role,ident,h,col))

        # Existing real-login writes: only connection lifetime is patched, outer rollback.
        for role,ident,h,col,paths in roles:
            existing=one(f"SELECT notification_id FROM notification WHERE {col}=%s AND status='SENT' ORDER BY notification_id LIMIT 1",(ident,))
            if existing is None:
                print(f'NOTE {role}: no existing SENT row; deterministic write fixture below still runs')
                continue
            nid=existing['notification_id']
            def real_write():
                with get_api_connection() as conn, conn.transaction(force_rollback=True):
                    @contextmanager
                    def shared():
                        with conn.transaction():
                            yield conn
                            conn.execute('RESET ROLE')
                    with patch.object(workflow,'get_api_connection',shared):
                        a=call('PATCH',paths[-1]+f'/{nid}/read',h)
                        require(a['status']=='READ' and a['read_at'] and a['notification_id']==nid,'Wrong write result')
                        require(call('PATCH',SHARED+f'/{nid}/read',h)==a,'Repeat changed result')
                require(one('SELECT status FROM notification WHERE notification_id=%s',(nid,))['status']=='SENT','Rollback failed')
            check(f'{role} real API login mark-read and rollback',real_write)

        # Deterministic fixtures, no reliance on existing notification status mix.
        tag='notification-regression-'+uuid4().hex
        with db.transaction(force_rollback=True):
            def fixture(patient, recipient_role, recipient, state):
                return one('''INSERT INTO notification(patient_id,recipient_patient_id,recipient_clinician_id,
                    notification_type,priority,title,message,status,created_at,sent_at,read_at)
                    VALUES (%s,%s,%s,'DEVICE_SYNC_OK','NORMAL',%s,%s,%s,now()-interval '3 minutes',
                    CASE WHEN %s IN ('SENT','READ') THEN now()-interval '2 minutes' END,
                    CASE WHEN %s='READ' THEN now()-interval '1 minute' END)
                    RETURNING notification_id''',(patient,recipient if recipient_role=='PATIENT' else None,
                    recipient if recipient_role=='CLINICIAN' else None,tag,tag,state,state,state))['notification_id']
            fixtures={}
            for role,ident,h,col,paths in roles:
                fixtures[role]={s:fixture(pid,role,ident,s) for s in ('PENDING','SENT','READ','CANCELLED')}
                fixtures[role]['SECOND_SENT']=fixture(pid,role,ident,'SENT')
            foreign={'PATIENT':fixture(op,'PATIENT',op,'SENT'),'CLINICIAN':fixture(op,'CLINICIAN',oc,'SENT')}
            hidden_name=fixture(op,'CLINICIAN',cid,'SENT')
            @contextmanager
            def shared_fixture():
                # Actual endpoint code sets restricted role; reset on successful savepoint.
                with db.transaction():
                    yield db
                    db.execute('RESET ROLE')
            with patch.object(workflow,'get_api_connection',shared_fixture), patch.object(dashboard,'get_api_connection',shared_fixture):
                for role,ident,h,col,paths in roles:
                    f=fixtures[role]
                    def visibility():
                        for path in paths:
                            listing(role,ident,h,col,path,limit=500)
                            listing(role,ident,h,col,path,True,500)
                        # Inspect fixtures directly, independent of inbox pagination.
                        require(one('SELECT status FROM notification WHERE notification_id=%s',(f['PENDING'],))['status']=='PENDING','Fixture changed')
                    check(f'{role} fixture visibility/order',visibility)
                    def rls():
                        with db.transaction(force_rollback=True):
                            with db.cursor() as cur:
                                (workflow._patient_context if role=='PATIENT' else workflow._clinician_context)(cur,ident)
                                cur.execute('SELECT notification_id FROM notification WHERE notification_id=%s',(foreign[role],))
                                require(cur.fetchone() is None,'Foreign row visible under RLS')
                                cur.execute("UPDATE notification SET status='READ',read_at=now() WHERE notification_id=%s RETURNING notification_id",(foreign[role],))
                                require(cur.fetchone() is None,'Foreign update allowed under RLS')
                    check(f'{role} direct RLS foreign read/write',rls)
                    for path in paths:
                        for nid in (f['PENDING'],f['CANCELLED'],foreign[role],fixtures['CLINICIAN' if role=='PATIENT' else 'PATIENT']['SENT'],9223372036854775807):
                            check(f'{role} {path} rejects {nid}',lambda:call('PATCH',path+f'/{nid}/read',h,404))
                        def already():
                            before=one('SELECT notification_id,status,read_at FROM notification WHERE notification_id=%s',(f['READ'],))
                            require(normalize(call('PATCH',path+f"/{f['READ']}/read",h))==before,'Existing READ timestamp changed')
                        check(f'{role} {path} existing READ idempotence',already)
                    for i,path in enumerate(paths):
                        nid=f['SENT' if i==0 else 'SECOND_SENT']
                        def mark():
                            before=counts(role,ident,h,col)
                            a=call('PATCH',path+f'/{nid}/read',h)
                            require(a['notification_id']==nid and a['status']=='READ' and a['read_at'],'Invalid mark-read response')
                            require(call('PATCH',SHARED+f'/{nid}/read',h)==a,'Repeat changed timestamp')
                            require(normalize(a)==one('SELECT notification_id,status,read_at FROM notification WHERE notification_id=%s',(nid,)),'DB write differs')
                            require(counts(role,ident,h,col)==before-1,'Unread count did not decrement exactly once')
                            listing(role,ident,h,col,path,True)
                        check(f'{role} {path} mark-read and dashboard consistency',mark)
                    check(f'{role} protected fixtures unchanged',lambda:require(all(one('SELECT status FROM notification WHERE notification_id=%s',(f[s],))['status']==s for s in ('PENDING','CANCELLED')) and one('SELECT status FROM notification WHERE notification_id=%s',(foreign[role],))['status']=='SENT','Protected row changed'))
                def privacy():
                    # Targeted page using count of rows preceding fixture in deterministic ordering.
                    offset=one('''SELECT count(*) AS n FROM notification n JOIN notification t ON t.notification_id=%s
                        WHERE n.recipient_clinician_id=%s AND n.status IN ('SENT','READ') AND
                        (n.sent_at,n.notification_id)>(t.sent_at,t.notification_id)''',(hidden_name,cid))['n']
                    a=listing('CLINICIAN',cid,ch,'recipient_clinician_id',SHARED,limit=1,offset=offset)
                    require(a and a[0]['notification_id']==hidden_name and a[0]['patient_name'] is None,'Unassigned patient name exposed')
                check('clinician patient-name privacy after assignment change',privacy)
        check('all inserted fixtures rolled back',lambda:require(one('SELECT count(*) AS n FROM notification WHERE title=%s',(tag,))['n']==0,'Fixture leak'))
    print(f'\nNotification regression: {len(PASSES)} passed, {len(FAILS)} failed')
    if FAILS:
        print('Failed checks:', '; '.join(FAILS))
    return 1 if FAILS else 0


if __name__=='__main__':
    sys.exit(main())
