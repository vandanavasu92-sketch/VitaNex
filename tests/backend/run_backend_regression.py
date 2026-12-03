"""Run VitaNex backend regression suites from the project root.

Usage: python tests/backend/run_backend_regression.py [--live-expiry]
Default: isolated unittest suites followed by five interactive DB suites.
--live-expiry: run ONLY the real HTTP expiry test with FastAPI running.
Never run on production/shared data. Existing scripts retain their own prompts.
"""
import argparse
import subprocess
import sys
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = ROOT / 'tests' / 'backend'
OFFLINE = ('test_patient_api_auth.py', 'test_patient_device_access.py',
           'test_patient_monitoring_access.py', 'test_vital_schemas.py',
           'test_clinical_schemas.py')
DATABASE = ('test_auth_regression.py', 'test_dashboard_api.py',
            'test_profile_api.py', 'test_notification_api.py',
            'test_monitoring_expiry_workers.py')
LIVE = 'test_monitoring_expiry_api.py'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-expiry', action='store_true')
    args = parser.parse_args()
    files = (LIVE,) if args.live_expiry else OFFLINE + DATABASE
    missing = [name for name in files if not (TEST_DIR / name).is_file()]
    if missing or not (ROOT / 'backend' / 'main.py').is_file():
        print('Incorrect project layout or missing files:', ', '.join(missing))
        return 1
    if (ROOT / 'monitoring_expiry_recovery.txt').exists():
        print('STOP: inspect monitoring_expiry_recovery.txt and verify restoration first.')
        return 1
    print('LOCAL SYNTHETIC DATABASE ONLY. Stop all workers and other writers.')
    print('Keep FastAPI running only for --live-expiry; otherwise stop it.')
    if input('Confirm database and process safety (type YES): ') != 'YES':
        return 1
    commands = []
    if args.live_expiry:
        commands.append((LIVE, [sys.executable, str(TEST_DIR / LIVE)]))
    else:
        for name in OFFLINE:
            commands.append((name, [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests/backend', '-p', name, '-v']))
        for name in DATABASE:
            commands.append((name, [sys.executable, str(TEST_DIR / name)]))
    results = []
    for name, command in commands:
        print(f'\n=== {name} ===', flush=True)
        start = monotonic()
        try:
            rc = subprocess.run(command, cwd=ROOT, check=False).returncode
        except KeyboardInterrupt:
            print('\nInterrupted: verify database restoration before rerunning.')
            return 130
        results.append((name, rc, monotonic() - start))
        if rc != 0:
            print('STOP: investigate failure and verify fixture cleanup before continuing.')
            break
    print('\n=== SUITE SUMMARY (not individual check counts) ===')
    for name, rc, elapsed in results:
        print(f'{"PASS" if rc == 0 else "FAIL"} {name} ({elapsed:.1f}s)')
    for name, _ in commands[len(results):]:
        print(f'NOT RUN {name}')
    passed = sum(rc == 0 for _, rc, _ in results)
    print(f'{passed}/{len(commands)} suites passed.')
    return 0 if passed == len(commands) else 1


if __name__ == '__main__':
    sys.exit(main())
