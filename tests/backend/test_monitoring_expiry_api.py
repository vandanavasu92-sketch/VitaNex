"""Live local regression test for one expired VitaNex monitoring plan.
Run from project root: python tests/backend/test_monitoring_expiry_api.py
Stop workers and other writers first. Never run against a shared/production DB.
Uses real HTTP, real login and committed DB changes; no mocks or grants.
"""
import json
import os
import sys
from getpass import getpass
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

BASE = 'http://127.0.0.1:8000'
PATIENT_ID = 1
PLAN_ID = 1
ENDPOINTS = {
    'plan': '/patients/me/monitoring-plan',
    'schedules': '/patients/me/monitoring-schedules',
    'dashboard': '/patients/me/dashboard',
    'vitals': '/patients/me/vitals?limit=50',
    'devices': '/patients/me/devices',
    'notifications': '/my/notifications',
    'alerts': '/my/alerts',
    'followups': '/my/follow-ups',
}
OPENER = build_opener(ProxyHandler({}))
RECOVERY = Path('monitoring_expiry_recovery.txt')


def request(path, token=None, payload=None):
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    body = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        body = json.dumps(payload).encode('utf-8')
    req = Request(BASE + path, data=body, headers=headers)
    try:
        with OPENER.open(req, timeout=60) as res:
            return res.status, json.loads(res.read())
    except HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read())
        except ValueError:
            return exc.code, None


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def snapshot(token, phase):
    results = {}
    for name, path in ENDPOINTS.items():
        code, body = request(path, token)
        print(f'{phase:10} {name:15} HTTP {code}', flush=True)
        results[name] = (code, body)
    return results


def db_connect(settings):
    return psycopg.connect(**settings, row_factory=dict_row, connect_timeout=10)


def get_plan(conn):
    return conn.execute('''SELECT plan_id, patient_id, status,
        end_date, (end_date < CURRENT_DATE) AS expired
        FROM public.monitoring_plan WHERE plan_id = %s AND patient_id = %s''',
        (PLAN_ID, PATIENT_ID)).fetchone()


def change_status(settings, old, new):
    with db_connect(settings) as conn:
        row = conn.execute('''UPDATE public.monitoring_plan SET status = %s
            WHERE plan_id = %s AND patient_id = %s AND status = %s
              AND end_date < CURRENT_DATE RETURNING plan_id''',
            (new, PLAN_ID, PATIENT_ID, old)).fetchone()
        check(row is not None, f'Expected exactly one {old} expired plan; no update made')
    # Connection context commits before the HTTP request.


def main():
    load_dotenv(Path.cwd() / '.env')
    check(not RECOVERY.exists(), f'Existing {RECOVERY} found. Verify previous restoration first.')
    host = os.environ['DB_HOST']
    check(host in ('localhost', '127.0.0.1', '::1'), 'Only a local database is allowed')
    check(os.environ['DB_NAME'] == 'vitanex', 'Only the cloned vitanex database is allowed')
    print('LOCAL DEVELOPMENT ONLY. Stop workers and concurrent writes first.')
    print(f'Database: {host}:{os.environ["DB_PORT"]}/{os.environ["DB_NAME"]}')
    check(input('Confirm this is the local synthetic DB (type YES): ') == 'YES', 'Cancelled')
    settings = dict(host=host, port=os.environ['DB_PORT'], dbname=os.environ['DB_NAME'],
                    user=os.getenv('DB_ADMIN_USER', 'postgres'),
                    password=getpass('Database admin password (Enter if none): '))
    with db_connect(settings) as conn:
        plan = get_plan(conn)
        check(plan and plan['status'] == 'ACTIVE' and plan['expired'],
              'Patient 1 / plan 1 must be ACTIVE and past its end date')
        # Verify there is no other active plan to make the expected 404 ambiguous.
        n = conn.execute("SELECT count(*) AS n FROM public.monitoring_plan WHERE patient_id=%s AND status='ACTIVE'", (PATIENT_ID,)).fetchone()['n']
        check(n == 1, 'Expected exactly one active monitoring plan for Patient 1')
    email = input('Patient 1 email: ').strip()
    code, login = request('/auth/login', payload={'email': email, 'password': getpass('Patient password: ')})
    check(code == 200 and isinstance(login, dict) and login.get('role') == 'PATIENT' and login.get('patient_id') == PATIENT_ID,
          f'Login must succeed as Patient 1 (HTTP {code})')
    token = login['access_token']
    baseline = snapshot(token, 'BEFORE')
    for name, (code, _) in baseline.items():
        check(code == 200, f'Baseline {name} expected 200, got {code}; no DB changes made')
    check(baseline['plan'][1].get('plan_id') == PLAN_ID and baseline['plan'][1].get('status') == 'ACTIVE', 'Unexpected baseline plan')
    check(isinstance(baseline['schedules'][1], list) and len(baseline['schedules'][1]) > 0, 'Baseline must include schedules')
    check(baseline['dashboard'][1]['patient']['patient_id'] == PATIENT_ID, 'Dashboard patient mismatch')
    # Recovery marker survives a hard interruption. Never contains credentials.
    RECOVERY.write_text("If interrupted, inspect plan 1 in the LOCAL database. If still COMPLETED solely because of this test, restore with:\n"
                        "UPDATE public.monitoring_plan SET status='ACTIVE' WHERE plan_id=1 AND patient_id=1 AND status='COMPLETED';\n"
                        "Verify the row, then remove this marker.\n", encoding='utf-8')
    attempted = False
    try:
        attempted = True
        change_status(settings, 'ACTIVE', 'COMPLETED')
        print('Temporary status committed: COMPLETED', flush=True)
        after = snapshot(token, 'AFTER')
        failures = []
        if after['plan'] != (404, {'detail': 'No active monitoring plan found'}):
            failures.append('monitoring plan must return the expected 404')
        if after['schedules'] != (200, []):
            failures.append('monitoring schedules must return 200 and []')
        # The expanded dashboard intentionally exposes the stored and effective plan state.
        before_dash, after_dash = baseline['dashboard'][1], after['dashboard'][1]
        if 'monitoring_plan' in before_dash:
            expected_dash = dict(before_dash)
            expected_dash['monitoring_plan'] = dict(before_dash['monitoring_plan'],
                                                    status='COMPLETED', effective_status='COMPLETED')
            expected_dash['monitoring_schedules'] = []
            expected_dash['next_scheduled_reading'] = None
            if after['dashboard'] != (200, expected_dash):
                failures.append('dashboard: unexpected change beyond the monitoring plan summary')
        elif after['dashboard'] != baseline['dashboard']:
            failures.append('dashboard: unexpected change in original dashboard response')
        for name in ENDPOINTS.keys() - {'plan', 'schedules', 'dashboard'}:
            if after[name] != baseline[name]:
                failures.append(f'{name}: HTTP status or response body changed')
        check(not failures, '; '.join(failures))
        print('PASS: all expected API changes and unchanged responses')
    finally:
        if attempted:
            with db_connect(settings) as conn:
                current = get_plan(conn)
            check(current is not None, 'Recovery failed: plan missing; inspect recovery marker')
            if current['status'] == 'COMPLETED':
                change_status(settings, 'COMPLETED', 'ACTIVE')
            else:
                check(current['status'] == 'ACTIVE', 'Unexpected status: manual recovery needed')
            with db_connect(settings) as conn:
                check(get_plan(conn)['status'] == 'ACTIVE', 'Restoration verification failed')
            RECOVERY.unlink()
            print('RESTORED: plan 1 status ACTIVE', flush=True)
            restored = snapshot(token, 'RESTORED')
            check(restored == baseline, 'Restored API responses differ from baseline')
            print('PASS: all restored API responses match baseline')
    print('PASS: monitoring expiry API regression test complete')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nInterrupted. Check restoration message / recovery marker.', file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        if RECOVERY.exists():
            print(f'Inspect {RECOVERY} before running again.', file=sys.stderr)
        sys.exit(1)
