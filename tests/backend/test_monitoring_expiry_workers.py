"""VitaNex local integration regression: real FastAPI routes and worker functions.
Run from project root: python tests/backend/test_monitoring_expiry_workers.py
Requires requirements-test.txt, local synthetic DB vitanex, no concurrent writers.
Uses real authentication and SQL. Route/worker connection providers are temporarily
redirected to an admin-owned rollback transaction with existing restricted SQL roles.
No application files, grants, or table rows are permanently changed. PostgreSQL
identity/sequence increments are NOT rolled back. Never use the integration DB.
"""
import os
import sys
from contextlib import contextmanager, ExitStack
from datetime import datetime, time, timedelta, timezone
from getpass import getpass
from pathlib import Path
from unittest.mock import patch
import json

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
PATIENT, PLAN, RULE = 1, 1, 1386
FAILURES = []
REVIEWS = []


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def test(label, fn):
    try:
        result = fn()
        if isinstance(result, list):
            summary = f' ({len(result)} rows)'
        elif isinstance(result, dict):
            summary = f': {result}' if ('worker ' in label or 'actual alert generation' in label) else ' (response verified)'
        else:
            summary = f': {result}' if result is not None else ''
        print(f'PASS {label}' + summary, flush=True)
        return True, result
    except Exception as exc:
        FAILURES.append(label)
        print(f'FAIL {label}: {type(exc).__name__}: {exc}', flush=True)
        return False, None


def review(message):
    REVIEWS.append(message)
    print('REVIEW: ' + message, flush=True)


def api(client, headers, method, path, expected=200, **kwargs):
    r = client.request(method, path, headers=headers, **kwargs)
    require(r.status_code == expected, f'{method} {path}: expected {expected}, got {r.status_code}: {r.text[:450]}')
    return r.json()


def login(client, role, ident, email):
    data = api(client, {}, 'POST', '/auth/login', json={'email': email, 'password': getpass(f'{role} password: ')})
    require(data['role'] == role and data[role.lower() + '_id'] == ident, f'Wrong {role} account')
    return {'Authorization': 'Bearer ' + data['access_token']}


def normalized(obj):
    if isinstance(obj, list):
        return sorted((normalized(x) for x in obj), key=lambda x: json.dumps(x, sort_keys=True))
    if isinstance(obj, dict):
        return {k: normalized(v) for k, v in obj.items()}
    return obj


def main():
    load_dotenv(ROOT / '.env')
    require(os.getenv('DB_NAME') == 'vitanex', 'DB_NAME must be exactly vitanex; refusing other databases')
    require(os.getenv('DB_HOST') in ('localhost', '127.0.0.1', '::1'), 'Local DB only')
    require((ROOT / 'backend/main.py').is_file(), 'Run from the project root')
    print(f"LOCAL SYNTHETIC DB ONLY: {os.environ['DB_HOST']}:{os.environ['DB_PORT']}/vitanex")
    print('Stop FastAPI and background workers and avoid concurrent database writes.')
    require(input('Type YES to continue: ') == 'YES', 'Cancelled')
    settings = dict(host=os.environ['DB_HOST'], port=os.environ['DB_PORT'], dbname='vitanex',
                    user=os.getenv('DB_ADMIN_USER', 'postgres'), password=getpass('Database admin password: '),
                    row_factory=dict_row, connect_timeout=10)
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.db.connection import get_api_connection
    from backend.services import alert_engine as ae, notification_worker as nw
    from backend.services.worker_db import worker_connection as actual_worker_connection
    from common.device_compatibility import is_device_compatible

    # Check the real API login can assume the roles used by the route handlers.
    with get_api_connection() as actual:
        require(actual.execute('SELECT current_database() AS db').fetchone()['db'] == 'vitanex', 'API login points at wrong DB')
        for role in ('vitanex_patient', 'vitanex_clinician', 'vitanex_auth'):
            with actual.transaction(force_rollback=True):
                actual.execute('SET LOCAL ROLE ' + role)
                require(actual.execute('SELECT current_user AS u').fetchone()['u'] == role, 'Role check failed')
        actual.rollback()
    print('PASS real API login database and role membership')
    if os.getenv('DB_WORKER_USER') and os.getenv('DB_WORKER_PASSWORD'):
        def worker_login_check():
            with actual_worker_connection() as (_, cur):
                cur.execute('SELECT current_database() AS db, current_user AS role')
                require(cur.fetchone() == {'db':'vitanex','role':'vitanex_service'}, 'Worker role/database mismatch')
        test('real worker login and role membership', worker_login_check)
    else:
        review('DB_WORKER_USER/DB_WORKER_PASSWORD not set; actual worker login not verified; role-level tests still run')

    with psycopg.connect(**settings, autocommit=True) as conn, TestClient(app, raise_server_exceptions=False) as client:
        require(conn.execute('SELECT current_database() AS db').fetchone()['db'] == 'vitanex', 'Wrong database')
        plan = conn.execute('''SELECT mp.*, p.clinician_id AS assigned_clinician, p.email AS patient_email,
             c.email AS clinician_email, (mp.end_date < CURRENT_DATE) AS expired
             FROM public.monitoring_plan mp JOIN public.patient p ON p.patient_id=mp.patient_id
             JOIN public.clinician c ON c.clinician_id=p.clinician_id
             WHERE mp.plan_id=%s AND mp.patient_id=%s''', (PLAN, PATIENT)).fetchone()
        require(plan and plan['status']=='ACTIVE' and plan['expired'], 'Plan 1 must be expired but ACTIVE')
        require(conn.execute("SELECT count(*) AS n FROM monitoring_plan WHERE patient_id=%s AND status='ACTIVE'", (PATIENT,)).fetchone()['n']==1, 'Expected one active plan')
        rule = conn.execute('SELECT * FROM alert_rule WHERE rule_id=%s AND plan_id=%s', (RULE, PLAN)).fetchone()
        require(rule and rule['enabled'] and rule['vital_type_id']==1 and rule['rule_type']=='THRESHOLD' and rule['measured_component']=='DIASTOLIC' and rule['context_type'] is None and rule['low_limit'] is not None and rule['low_limit']>50, 'Expected known Patient 1 rule 1386 with lower diastolic threshold > 50')
        phead = login(client, 'PATIENT', PATIENT, plan['patient_email'])
        chead = login(client, 'CLINICIAN', plan['assigned_clinician'], plan['clinician_email'])
        print('PASS real patient and clinician authentication')
        devices = conn.execute('SELECT device_id, device_type FROM device WHERE patient_id=%s ORDER BY device_id', (PATIENT,)).fetchall()
        device = next((d for d in devices if is_device_compatible(2,d['device_type'])), None)
        foreign = conn.execute('SELECT device_id FROM device WHERE patient_id<>%s ORDER BY device_id LIMIT 1', (PATIENT,)).fetchone()
        alert = conn.execute('SELECT alert_id FROM alert WHERE patient_id=%s ORDER BY alert_id LIMIT 1', (PATIENT,)).fetchone()
        historic = datetime.combine(plan['start_date'] + (plan['end_date']-plan['start_date'])//2, time(12), tzinfo=timezone.utc)
        current = datetime.now(timezone.utc)-timedelta(seconds=5)
        require(historic < current, 'Invalid historical fixture date')

        @contextmanager
        def route_connection():
            # Keep real role/RLS SQL in route handlers; only connection ownership changes.
            with conn.transaction():
                conn.execute('SET CONSTRAINTS ALL DEFERRED')
                yield conn
                conn.execute('RESET ROLE')
                conn.execute("SELECT set_config('app.patient_id','',true), set_config('app.clinician_id','',true)")

        @contextmanager
        def worker_connection():
            with conn.transaction(), conn.cursor() as cur:
                cur.execute('SET LOCAL ROLE vitanex_service')
                yield conn, cur
                cur.execute('RESET ROLE')

        def add_reading(payload):
            result = api(client, phead, 'POST', '/patients/me/vitals', 201, json=payload)
            rid = result['reading_id']
            owner = conn.execute('SELECT patient_id, vital_type_id FROM vital_reading WHERE reading_id=%s', (rid,)).fetchone()
            require(owner == {'patient_id': PATIENT, 'vital_type_id': payload['vital_type_id']}, 'Wrong reading ownership/type')
            detail = api(client, phead, 'GET', f'/patients/me/vitals/{rid}')
            require(detail['reading_id']==rid and detail['vital_type_id']==payload['vital_type_id'], 'Detail mismatch')
            if 'blood_pressure' in payload:
                for k,v in payload['blood_pressure'].items():
                    require(detail[k]==v, 'BP detail mismatch')
            if 'numeric_value' in payload:
                require(float(detail['numeric_value'])==float(payload['numeric_value']), 'Numeric detail mismatch')
            hist = api(client,phead,'GET','/patients/me/vitals',params={'vital_type_id':payload['vital_type_id'],'recorded_from':payload['recorded_at'],'recorded_to':(datetime.fromisoformat(payload['recorded_at'])+timedelta(seconds=1)).isoformat()})
            require(any(row['reading_id']==rid for row in hist['items']), 'Reading missing from history')
            return rid

        def worker_call(fn):
            # Each real worker is tested against the same phase state; undo its writes.
            with conn.transaction(force_rollback=True):
                result = fn()
                conn.execute('SET CONSTRAINTS ALL IMMEDIATE')
                return result

        def evaluate(rid, expected_active):
            with conn.transaction(force_rollback=True):
                result = ae.evaluate_recent_readings(after_reading_id=rid-1,batch_size=1)
                require(result['readings_evaluated']==1 and result['last_reading_id']==rid,'Worker did not select fixture reading')
                evidence = conn.execute('SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s AND rule_id=%s',(rid,RULE)).fetchone()['n']
                conn.execute('SET CONSTRAINTS ALL IMMEDIATE')
                require(evidence==(1 if expected_active else 0), f'Expected evidence {int(expected_active)}, found {evidence}; worker result {result}')
                return {'evidence_for_rule':evidence, **result}

        def phase(status):
            print('\n=== ' + status + ' (rollback-only) ===', flush=True)
            results = {}
            with conn.transaction(force_rollback=True):
                conn.execute('UPDATE monitoring_plan SET status=%s WHERE plan_id=%s AND patient_id=%s',(status,PLAN,PATIENT))
                active = status=='ACTIVE'
                def monitoring():
                    body = api(client,phead,'GET','/patients/me/monitoring-plan',200 if active else 404)
                    if active: require(body['plan_id']==PLAN and body['status']=='ACTIVE','Wrong plan')
                    else: require(body['detail']=='No active monitoring plan found','Wrong 404 message')
                    schedules = api(client,phead,'GET','/patients/me/monitoring-schedules')
                    require(bool(schedules)==active,'Unexpected schedule visibility')
                    return len(schedules)
                test(status+' monitoring plan and schedules',monitoring)
                routes = {'catalog':(phead,'/vitals/types'), 'patient devices':(phead,'/patients/me/devices'),
                          'clinician profile':(chead,'/clinicians/me'), 'assigned patient':(chead,f'/clinicians/patients/{PATIENT}'),
                          'clinician alerts':(chead,'/alerts'), 'clinician followups':(chead,f'/follow-ups?patient_id={PATIENT}'),
                          'clinician notifications':(chead,'/notifications')}
                if devices: routes['device status history']=(phead,f"/patients/me/devices/{devices[0]['device_id']}/status-history")
                if alert: routes['clinician alert detail']=(chead,f"/alerts/{alert['alert_id']}")
                else: review('No existing Patient 1 alert; clinician alert detail skipped')
                for name,(headers,path) in routes.items():
                    def get_response(h=headers,p=path,n=name):
                        body=api(client,h,'GET',p)
                        if n=='catalog': require(len(body)==9,'Expected nine vital types')
                        if n=='assigned patient': require(body['patient_id']==PATIENT,'Wrong assigned patient')
                        return normalized(body)
                    ok, body=test(status+' '+name,get_response)
                    if ok: results[name]=body
                # Write tests use real POST and GET routes, same database transaction.
                def scalar(): return add_reading({'vital_type_id':2,'numeric_value':80,'source':'MANUAL','recorded_at':current.isoformat()})
                test(status+' manual heart rate + history/detail',scalar)
                if device:
                    test(status+' compatible device heart rate',lambda: add_reading({'vital_type_id':2,'numeric_value':81,'source':'DEVICE','device_id':device['device_id'],'recorded_at':current.isoformat()}))
                else: review('No compatible Patient 1 heart-rate device; device POST skipped')
                if foreign:
                    test(status+' foreign device denied',lambda: api(client,phead,'POST','/patients/me/vitals',404,json={'vital_type_id':2,'numeric_value':80,'source':'DEVICE','device_id':foreign['device_id'],'recorded_at':current.isoformat()}))
                test(status+' invalid BP denied',lambda: api(client,phead,'POST','/patients/me/vitals',422,json={'vital_type_id':1,'recorded_at':current.isoformat(),'blood_pressure':{'systolic':50,'diastolic':80}}))
                test(status+' clinician cannot POST patient vital',lambda: api(client,chead,'POST','/patients/me/vitals',401,json={'vital_type_id':2,'numeric_value':80,'recorded_at':current.isoformat()}))
                # Alert rule lookup uses exact conditions in the existing evaluator.
                def rule_selection():
                    n=conn.execute('''SELECT count(*) AS n FROM alert_rule r JOIN monitoring_plan mp ON mp.plan_id=r.plan_id
                         WHERE mp.patient_id=%s AND mp.status='ACTIVE' AND r.vital_type_id=1 AND r.enabled AND r.rule_id=%s''',(PATIENT,RULE)).fetchone()['n']
                    require(n==int(active),'Unexpected rule selection'); return n
                test(status+' alert rule selection',rule_selection)
                for label,when in [('historical',historic),('post-expiry',current)]:
                    ok,rid=test(status+' '+label+' BP entry',lambda w=when: add_reading({'vital_type_id':1,'recorded_at':w.isoformat(),'blood_pressure':{'systolic':120,'diastolic':50}}))
                    if ok:
                        ok,value=test(status+' '+label+' actual alert generation (current code behavior)',lambda r=rid: evaluate(r,active))
                        if ok: results['alert '+label]=value
                for name,fn in [('followup reminders',nw.create_followup_notifications),('overdue reading notifications',nw.create_reading_overdue_notifications),('critical alert escalation',nw.escalate_unacknowledged_critical_alerts),('notification dispatch',nw.dispatch_pending_notifications),('pending count',nw.count_pending_notifications)]:
                    ok,val=test(status+' worker '+name,lambda f=fn: worker_call(f))
                    if ok: results['worker '+name]=val
            print('ROLLED BACK '+status+' phase; test rows not committed',flush=True)
            return results

        with ExitStack() as stack:
            for module in ('vitals','monitoring','devices','clinicians','clinical_workflows'):
                stack.enter_context(patch('backend.api.'+module+'.get_api_connection',route_connection))
            stack.enter_context(patch.object(ae,'worker_connection',worker_connection))
            stack.enter_context(patch.object(nw,'worker_connection',worker_connection))
            before=phase('ACTIVE')
            after=phase('COMPLETED')
        for name in before.keys() & after.keys():
            if name.startswith('alert '): continue
            if name.startswith('worker '):
                if before[name]!=after[name]: review(f'{name} returned different counts: {before[name]} vs {after[name]}; inspect candidate rows/time boundaries')
                elif before[name] in (0, {'patient_overdue_notifications':0,'clinician_escalations':0}): review(f'{name}: no work returned; generation not proven by this dataset/batch')
                else: print('PASS unchanged worker result '+name)
            else: test('unchanged '+name,lambda n=name: require(before[n]==after[n], 'Response changed'))
        review('Historical alert policy: current evaluator ignores COMPLETED plans even for readings recorded before expiration; confirm desired behavior with Member 3, including whether rules created later apply retroactively.')
        review('Post-expiry alert policy: current evaluator can evaluate out-of-date ACTIVE plans; decide whether to add reading-date validity checks.')
        review('Notification batches are global, not Patient 1-specific; equal counts do not prove identical recipient rows.')
        restored=conn.execute('SELECT status FROM monitoring_plan WHERE plan_id=%s',(PLAN,)).fetchone()['status']
        require(restored=='ACTIVE','Original plan status not restored')
        print('PASS original plan status restored: ACTIVE')
    print(f'\nSUMMARY: {len(FAILURES)} failed checks; {len(REVIEWS)} review items. No test row changes committed. Sequences may advance.')
    if FAILURES:
        print('Failed checks: '+ '; '.join(FAILURES))
        return 1
    print('PASS executed regression assertions. Review policy items before enabling expiry job.')
    return 0


if __name__=='__main__':
    try:
        sys.exit(main())
    except (Exception, KeyboardInterrupt) as exc:
        print(f'ABORT: {type(exc).__name__}: {exc}',file=sys.stderr)
        sys.exit(1)
