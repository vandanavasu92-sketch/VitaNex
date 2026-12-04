"""Real API/worker integration helpers. Commits fixtures ONLY in an empty dedicated DB."""
import os, sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from getpass import getpass
from uuid import uuid4
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

def require(condition, message):
    if not condition:
        raise AssertionError(message)

class Suite:
    def __init__(self, db, client):
        self.db, self.client = db, client
        self.password = 'Integration-' + uuid4().hex
        self.results = []
    def one(self, sql, args=()):
        return self.db.execute(sql, args).fetchone()
    def rows(self, sql, args=()):
        return self.db.execute(sql, args).fetchall()
    def count(self, sql, args=()):
        return self.one(sql,args)['n']
    def call(self, method, path, token=None, expected=200, **kw):
        r = self.client.request(method, path, headers={'Authorization':'Bearer '+token} if token else {}, **kw)
        require(r.status_code == expected, f'{method} {path}: expected {expected}, got {r.status_code}')
        return r.json()
    def login(self, email, role, identity, password=None):
        b = self.call('POST','/auth/login',json={'email':email,'password':password or self.password})
        require(b['role']==role and b[role.lower()+'_id']==identity, 'Login identity mismatch')
        return b['access_token']
    def step(self, label, fn):
        try:
            fn()
        except Exception as exc:
            self.results.append((label,'FAIL'))
            print(f'FAIL {label}: {type(exc).__name__}: {exc}', flush=True)
            raise
        self.results.append((label,'PASS'))
        print('PASS '+label, flush=True)
    def fixture(self):
        from backend.auth.routes import password_hasher
        for i in (1,2):
            email=f'clinician{i}@integration.example.com'
            cid=self.one("INSERT INTO clinician(first_name,last_name,email) VALUES ('Integration','Clinician',%s) RETURNING clinician_id",(email,))['clinician_id']
            self.db.execute("INSERT INTO user_account(email,password_hash,role,clinician_id) VALUES (%s,%s,'CLINICIAN',%s)",(email,password_hasher.hash(self.password),cid))
            setattr(self,f'c{i}',cid)
            setattr(self,f'ct{i}',self.login(email,'CLINICIAN',cid))
        for i in (1,2):
            email=f'patient{i}@integration.example.com'
            body=dict(first_name='Integration',last_name=f'Patient{i}',email=email,date_of_birth='1990-01-01',password=self.password,confirm_password=self.password)
            reg=self.call('POST','/auth/register/patient',expected=201,json=body)
            pid=reg['patient_id']; cid=reg['clinician_id']
            require(self.one('SELECT clinician_id FROM patient WHERE patient_id=%s',(pid,))['clinician_id']==cid,'Assignment mismatch')
            setattr(self,f'p{i}',pid); setattr(self,f'pt{i}',self.login(email,'PATIENT',pid)); setattr(self,f'body{i}',body)
        self.cid=self.one('SELECT clinician_id FROM patient WHERE patient_id=%s',(self.p1,))['clinician_id']
        self.ct=self.ct1 if self.cid==self.c1 else self.ct2
        self.other_ct=self.ct2 if self.cid==self.c1 else self.ct1
        require(self.one('SELECT clinician_id FROM patient WHERE patient_id=%s',(self.p2,))['clinician_id']!=self.cid,'Expected load-balanced assignment to distinct clinicians')
    def monitoring(self):
        self.plan=self.one("INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date,end_date) VALUES (%s,%s,'Integration plan',current_date-5,current_date+5) RETURNING plan_id",(self.p1,self.cid))['plan_id']
        self.schedule=self.one("INSERT INTO monitoring_schedule(plan_id,vital_type_id,frequency_type,scheduled_time,expected_source,escalation_delay_minutes) VALUES (%s,3,'DAILY','09:00','MANUAL',30) RETURNING schedule_id",(self.plan,))['schedule_id']
        for i in (1,2):
            pid=getattr(self,f'p{i}')
            did=self.one("INSERT INTO device(patient_id,device_type,device_name,device_identifier) VALUES (%s,'PULSE_OXIMETER','Integration oximeter',%s) RETURNING device_id",(pid,f'integration-device-{i}'))['device_id']
            setattr(self,f'd{i}',did)
            self.db.execute("INSERT INTO device_status_history(device_id,event_type,occurred_at,received_at) VALUES (%s,'CONNECTED',now(),now())",(did,))
    def reading(self, value, minutes=5, token=None, **extra):
        body=dict(vital_type_id=3,numeric_value=value,source='MANUAL',recorded_at=(datetime.now(timezone.utc)-timedelta(minutes=minutes)).isoformat())
        body.update(extra)
        return self.call('POST','/patients/me/vitals',token or self.pt1,201,json=body)['reading_id']
    def dashboard(self, token=None):
        return self.call('GET','/patients/me/dashboard',token or self.pt1)

@contextmanager
def session():
    import psycopg
    from psycopg.rows import dict_row
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    host=os.getenv('DB_HOST'); name=os.getenv('DB_NAME','')
    require(host in ('localhost','127.0.0.1','::1') and name.startswith('vitanex_integration_test_'), 'Refusing database: use localhost and vitanex_integration_test_<suffix>')
    require(os.getenv('DB_API_USER') and os.getenv('DB_API_PASSWORD'),'Missing API login settings')
    require(os.getenv('JWT_SECRET_KEY'),'Missing JWT secret')
    print(f'Writes will COMMIT in {host}:{os.getenv("DB_PORT")}/{name}. Stop all server/worker processes. No cleanup is automatic.')
    require(input('Type the dedicated database name to confirm: ')==name,'Cancelled')
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.db.connection import get_api_connection
    with psycopg.connect(host=host,port=os.environ['DB_PORT'],dbname=name,user=os.getenv('DB_ADMIN_USER','postgres'),password=getpass('Database admin password: '),row_factory=dict_row,autocommit=True,connect_timeout=10) as db:
        for table in ('clinician','patient','user_account','device','monitoring_plan','vital_reading','notification','alert','follow_up'):
            require(db.execute(f'SELECT count(*) AS n FROM public.{table}').fetchone()['n']==0,f'Not a fresh database: {table} contains rows')
        with get_api_connection() as api:
            require(api.execute('SELECT current_database() AS db').fetchone()['db']==name,'Wrong API database')
            for role in ('vitanex_auth','vitanex_patient','vitanex_clinician'):
                with api.transaction(force_rollback=True):
                    api.execute(f'SET LOCAL ROLE {role}')
                    require(not api.execute('SELECT rolsuper OR rolbypassrls AS unsafe FROM pg_roles WHERE rolname=current_user').fetchone()['unsafe'],'Unsafe API role')
        with TestClient(app,client=('127.0.0.1',50000)) as client:
            s=Suite(db,client)
            try:
                yield s
            finally:
                print('\n=== EXECUTED CHECKS ===')
                for label,status in s.results: print(status,label)
                print(f'{sum(x[1]=="PASS" for x in s.results)}/{len(s.results)} executed checks passed. After failure, later checks are NOT RUN. Database retained for inspection.')
