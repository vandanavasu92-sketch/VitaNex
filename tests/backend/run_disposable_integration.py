"""Internal child of tests/frontend/run_auth_ui.py; never use on a source DB."""
import os, re, sys
from pathlib import Path
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from integration_support import Suite, require
from phase4_full_integration_test import run as phase4
from phase5_full_integration_test import run as phase5
from test_notification_security import run as security

TABLES = ('clinician','patient','device','device_status_history','vital_type','vital_reading',
          'blood_pressure_detail','step_aggregate','sleep_session','reading_context','monitoring_plan',
          'monitoring_schedule','scheduled_reading_occurrence','alert_rule','alert','alert_evidence',
          'alert_status_history','notification','clinical_review','clinical_note','follow_up','user_account')

def main():
    name=os.environ.get('DB_NAME','')
    require(re.fullmatch(r'vitanex_ui_test_[0-9a-f]{12}',name) and name==os.getenv('VITANEX_UI_DB') and os.getenv('DB_HOST') in ('localhost','127.0.0.1','::1'),'Refusing non-disposable DB')
    with psycopg.connect(host=os.environ['DB_HOST'],port=os.environ['DB_PORT'],dbname=name,user=os.getenv('DB_ADMIN_USER','postgres'),password=os.environ['VITANEX_UI_ADMIN_PASSWORD'],row_factory=dict_row,autocommit=True) as db:
        require(db.execute('SELECT current_database() AS db').fetchone()['db']==name,'Wrong database')
        found={r['tablename'] for r in db.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()}
        require(set(TABLES)<=found,'Required tables missing: '+str(set(TABLES)-found))
        print('\n=== Synthetic dataset audit (read only) ===',flush=True)
        for t in TABLES:
            q=sql.SQL('SELECT count(*) AS n,pg_table_size({}::regclass) AS table_bytes,pg_indexes_size({}::regclass) AS index_bytes FROM {}').format(sql.Literal('public.'+t),sql.Literal('public.'+t),sql.Identifier('public',t))
            print(t,db.execute(q).fetchone(),flush=True)
        checks={
            'one million primary readings':"SELECT count(*)>=1000000 AS ok FROM vital_reading",
            'nine reading categories':"SELECT count(DISTINCT vital_type_id)=9 AS ok FROM vital_reading",
            'no wellness clinical alerts':"SELECT NOT EXISTS(SELECT 1 FROM alert WHERE vital_type_id IN (8,9)) AS ok",
            'valid structured readings have details':"SELECT NOT EXISTS(SELECT 1 FROM vital_reading r LEFT JOIN blood_pressure_detail b USING(reading_id) LEFT JOIN step_aggregate s USING(reading_id) LEFT JOIN sleep_session l USING(reading_id) WHERE r.quality_status='VALID' AND ((r.vital_type_id=1 AND b.reading_id IS NULL) OR (r.vital_type_id=8 AND s.reading_id IS NULL) OR (r.vital_type_id=9 AND l.reading_id IS NULL))) AS ok",
            'reading timestamps ordered':"SELECT NOT EXISTS(SELECT 1 FROM vital_reading WHERE received_at<recorded_at) AS ok",
            'device ownership':"SELECT NOT EXISTS(SELECT 1 FROM vital_reading r JOIN device d USING(device_id) WHERE r.patient_id<>d.patient_id) AS ok",
            'alert evidence quality':"SELECT NOT EXISTS(SELECT 1 FROM alert_evidence e JOIN vital_reading r USING(reading_id) WHERE r.quality_status<>'VALID') AS ok",
            'notification recipient exclusivity':"SELECT NOT EXISTS(SELECT 1 FROM notification WHERE (recipient_patient_id IS NULL)=(recipient_clinician_id IS NULL)) AS ok",
            'occurrence matches valid reading':"SELECT NOT EXISTS(SELECT 1 FROM scheduled_reading_occurrence o JOIN vital_reading r ON r.reading_id=o.matched_reading_id WHERE r.quality_status<>'VALID') AS ok",
        }
        failures=[]
        for label,query in checks.items():
            passed=db.execute(query).fetchone()['ok']; print(('PASS ' if passed else 'FAIL ')+label,flush=True)
            if not passed: failures.append(label)
        # Fresh fixtures for the existing Phase 4/5 suites, only in the clone.
        # No CASCADE: an unexpected referencing table causes an error rather than deletion.
        require(found==set(TABLES),'Unexpected public tables; refusing clone reset: '+str(found-set(TABLES)))
        def reset_clone():
            require(db.execute('SELECT current_database() AS db').fetchone()['db']==name,'Wrong database before reset')
            db.execute(sql.SQL('TRUNCATE TABLE {} RESTART IDENTITY').format(sql.SQL(', ').join(sql.Identifier('public',t) for t in TABLES if t!='vital_type')))
        reset_clone()
        # This existing SQL suite explicitly begins and rolls back a transaction.
        # Only its two psql display/error directives are removed for psycopg.
        print('=== Phase 2 database constraints and RLS ===',flush=True)
        phase2=Path(__file__).resolve().parents[1]/'database'/'phase2_full_integration_test.sql'
        script='\n'.join(line for line in phase2.read_text(encoding='utf-8-sig').splitlines() if not line.lstrip().startswith('\\set '))
        try:
            with db.cursor() as cur:
                cur.execute(script,prepare=False)
                while True:
                    if cur.description and {'section','status','test_name'} <= {c.name for c in cur.description}:
                        for row in cur.fetchall(): print(row,flush=True)
                    if not cur.nextset(): break
            print('PASS Phase 2 database SQL suite',flush=True)
        except Exception as exc:
            db.execute('ROLLBACK')
            failures.append('Phase 2 database SQL suite')
            print('FAIL Phase 2 database SQL suite:',exc,flush=True)
        reset_clone()
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.db.connection import get_api_connection
        with get_api_connection() as api:
            require(api.execute('SELECT current_database() AS db').fetchone()['db']==name,'API database mismatch')
            for role in ('vitanex_auth','vitanex_patient','vitanex_clinician'):
                with api.transaction(force_rollback=True):
                    api.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    require(not api.execute('SELECT rolsuper OR rolbypassrls AS unsafe FROM pg_roles WHERE rolname=current_user').fetchone()['unsafe'],'Unsafe API role')
        with TestClient(app,client=('127.0.0.1',50000)) as client:
            s=Suite(db,client)
            try:
                phase4(s); phase5(s); security(s)
            finally:
                print('\nBackend executed:',s.results,flush=True)
        require(not failures,'Dataset audit failures: '+', '.join(failures))
if __name__=='__main__': main()
