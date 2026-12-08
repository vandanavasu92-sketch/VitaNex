"""Run only against a disposable clone of local synthetic VitaNex data."""
import argparse, os, sys, time, subprocess, socket, uuid, getpass, urllib.request, tempfile
from pathlib import Path
import psycopg
from psycopg import sql
from dotenv import load_dotenv
ROOT = Path(__file__).resolve().parents[2]

def wait(url, proc):
    for _ in range(90):
        if proc.poll() is not None: raise RuntimeError('Server exited; inspect terminal output')
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200: return
        except OSError: pass
        time.sleep(1)
    raise RuntimeError('Server did not become ready: '+url)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--headed',action='store_true'); p.add_argument('--source-database',choices=('vitanex','vitanex_latest_test','vitanex_monitoring_validation'),default='vitanex',help='Local synthetic database to clone (default: vitanex)'); mode=p.add_mutually_exclusive_group(); mode.add_argument('--reset-disabled',action='store_true'); mode.add_argument('--reset-enabled',action='store_true'); scope=p.add_mutually_exclusive_group(); scope.add_argument('--ui-only',action='store_true'); scope.add_argument('--backend-only',action='store_true'); p.add_argument('--grep',help='Playwright test title regular expression; requires --ui-only'); args=p.parse_args()
    if args.grep and not args.ui_only: p.error('--grep requires --ui-only')
    load_dotenv(ROOT/'.env')
    if os.getenv('DB_HOST') not in ('localhost','127.0.0.1','::1'):
        raise SystemExit('Refusing: source database must be on local PostgreSQL.')
    if args.source_database not in ('vitanex','vitanex_latest_test','vitanex_monitoring_validation'):
        raise SystemExit('Refusing: source must be an approved local synthetic database.')
    required=['DB_PORT','DB_API_USER','DB_API_PASSWORD','JWT_SECRET_KEY'] + ([] if args.ui_only else ['DB_WORKER_USER','DB_WORKER_PASSWORD'])
    missing=[k for k in required if not os.getenv(k)]
    if missing: raise SystemExit('Missing .env settings: '+', '.join(missing))
    for port in (() if args.backend_only else (8011,5174)):
        with socket.socket() as s:
            if s.connect_ex(('127.0.0.1',port))==0: raise SystemExit(f'Port {port} already in use.')
    if input('Local SYNTHETIC data only. Stop development FastAPI/workers and disconnect DBeaver from the source database. Type YES: ')!='YES': return 1
    admin=getpass.getpass('PostgreSQL admin password: ')
    settings=dict(host=os.environ['DB_HOST'],port=os.environ['DB_PORT'],user=os.getenv('DB_ADMIN_USER','postgres'),password=admin,dbname='postgres',autocommit=True)
    modes=[True] if args.reset_disabled else [False] if args.reset_enabled else [False,True]
    results=[]
    if not args.ui_only:
        results.append(('backend + data + workers', run_backend(settings,admin,args.source_database)))
    if args.backend_only: modes=[]
    for disabled in modes:
        label='reset-disabled' if disabled else 'reset-enabled'
        print('\n=== Integrated UI: '+label+' ===',flush=True)
        code=run_mode(args,settings,admin,disabled,args.source_database)
        results.append((label,code))
    if not args.backend_only and not args.grep:
        with tempfile.TemporaryDirectory(prefix='vitanex-build-') as build:
            rc=subprocess.call(['node','node_modules/vite/bin/vite.js','build','--outDir',build],cwd=ROOT/'frontend')
            results.append(('production frontend build',rc))
    for label,code in results: print(f'{label}: {"PASS" if code==0 else "FAIL"} (exit {code})')
    return int(any(code!=0 for _,code in results))

def run_backend(settings,admin,source_database):
    name='vitanex_ui_test_'+uuid.uuid4().hex[:12]
    env=dict(os.environ,DB_NAME=name,VITANEX_UI_DB=name,VITANEX_UI_ADMIN_PASSWORD=admin,VITANEX_LOCAL_EMAIL_CHANGE_DEMO='false',VITANEX_LOCAL_RESET_DEMO='true')
    files=('test_patient_api_auth.py','test_patient_device_access.py','test_patient_monitoring_access.py','test_vital_schemas.py','test_clinical_schemas.py')
    created=False; codes=[]
    with psycopg.connect(**settings) as conn:
        try:
            conn.execute(sql.SQL('CREATE DATABASE {} TEMPLATE {}').format(sql.Identifier(name),sql.Identifier(source_database))); created=True
            print('Disposable backend database:',name,flush=True)
            for file in files:
                print('=== '+file+' ===',flush=True)
                codes.append(subprocess.call([sys.executable,'-m','unittest','discover','-s','tests/backend','-p',file,'-v'],cwd=ROOT,env={k:v for k,v in env.items() if k!='VITANEX_UI_ADMIN_PASSWORD'}))
            codes.append(subprocess.call([sys.executable,'tests/backend/run_disposable_integration.py'],cwd=ROOT,env=env))
        finally:
            if created:
                conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
                print('Removed disposable database:',name,flush=True)
    return int(any(codes))

def run_mode(args,settings,admin,disabled,source_database):
    name='vitanex_ui_test_'+uuid.uuid4().hex[:12]
    env=dict(os.environ,DB_NAME=name,VITANEX_LOCAL_RESET_DEMO='false' if disabled else 'true',VITANEX_UI_ADMIN_PASSWORD=admin,VITANEX_UI_DB=name,VITANEX_UI_PYTHON=sys.executable,VITANEX_UI_HEADED='1' if args.headed else '0',VITANEX_UI_MODE='reset-disabled' if disabled else 'reset-enabled',VITANEX_LOCAL_EMAIL_CHANGE_DEMO='false')
    frontend=ROOT/'frontend'; procs=[]; created=False
    with psycopg.connect(**settings) as conn:
        try:
            conn.execute(sql.SQL('CREATE DATABASE {} TEMPLATE {}').format(sql.Identifier(name),sql.Identifier(source_database))); created=True
            print('Disposable database:',name,flush=True)
            # Do not pass admin password to web servers.
            server_env={k:v for k,v in env.items() if k!='VITANEX_UI_ADMIN_PASSWORD'}
            backend=subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port','8011'],cwd=ROOT,env=server_env); procs.append(backend)
            wait('http://127.0.0.1:8011/health',backend)
            vite=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--config','../tests/frontend/vite.e2e.config.mjs'],cwd=frontend,env=server_env); procs.append(vite)
            wait('http://127.0.0.1:5174/api/health',vite)
            return subprocess.call(['node','node_modules/@playwright/test/cli.js','test','--config','../tests/frontend/playwright.config.mjs']+(['--grep',args.grep] if args.grep else []),cwd=frontend,env=env)
        finally:
            for proc in reversed(procs):
                if proc.poll() is None:
                    proc.terminate()
                    try: proc.wait(timeout=10)
                    except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            if created:
                conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
                print('Removed disposable database:',name)
if __name__=='__main__': sys.exit(main())
