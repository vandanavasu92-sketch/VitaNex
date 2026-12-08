"""Resume Phase 7 from existing evidence; no performance reruns or source changes."""
import argparse, csv, json, os, subprocess, sys
from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[2]
SOURCE='vitanex_latest_test'
TARGET='vitanex_monitoring_validation'
INDEXES="""CREATE INDEX idx_notification_patient_delivered ON public.notification (recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_notification_clinician_delivered ON public.notification (recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_alert_rule_plan ON public.alert_rule (plan_id);
CREATE INDEX idx_followup_patient_open ON public.follow_up (patient_id, due_at DESC, followup_id DESC) WHERE status='OPEN';"""
RLS="""ALTER POLICY sel_scheduled_reading_occurrence ON public.scheduled_reading_occurrence USING (CASE current_setting('role')
 WHEN 'vitanex_patient' THEN public.vitanex_owner_scheduled_reading_occurrence(schedule_id) = public.vitanex_patient_identity()
 WHEN 'vitanex_clinician' THEN public.vitanex_is_assigned(public.vitanex_owner_scheduled_reading_occurrence(schedule_id))
 ELSE false END);"""
def docker(*args, inp=None):
    r=subprocess.run(['docker','exec','-i','rutgers_postgresql',*args],input=inp,text=True,encoding='utf-8',capture_output=True)
    if r.returncode: raise RuntimeError(r.stderr or r.stdout)
    return r.stdout.strip()
def sql(db,q): return docker('psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,inp=q)
def read(p):
    with p.open(newline='',encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--confirm-local-synthetic',action='store_true',required=True);p.add_argument('--results',type=Path,required=True);a=p.parse_args()
    evidence=a.results.resolve(); v=json.loads((evidence/'validation.json').read_text());
    if not v.get('source_unchanged') or not v.get('rls_candidate') or v.get('measured_executions')!=378:raise RuntimeError('Unexpected benchmark evidence')
    norm=lambda s:' '.join(s.split())
    ddl='BEGIN;\n'+INDEXES+'\n'+RLS+'\nCOMMIT;'
    if norm((evidence/'selected_optimization.sql').read_text())!=norm(ddl):raise RuntimeError('Optimization SQL differs from reviewed candidate')
    rows=read(evidence/'scalability.csv');sizes=read(evidence/'storage.csv');load=read(evidence/'fresh_loading.csv')[0]
    pairs={(int(r['patients']),r['variant'],r['test']):r for r in rows}
    if len(rows)!=54 or len(pairs)!=54:raise RuntimeError('Expected 54 scalability rows')
    for n in (750,1500,3000):
        tests={k[2] for k in pairs if k[:2]==(n,'baseline')}
        if len(tests)!=9 or any(pairs[n,'baseline',t]['result_rows']!=pairs[n,'optimized',t]['result_rows'] for t in tests):raise RuntimeError('Incomplete or inconsistent comparison')
    for f in ('write_probe.csv','concurrency.csv','fresh_tables.csv','distribution_summary.csv'):read(evidence/f)
    out=evidence/('completion_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));out.mkdir()
    (out/'06_phase7_indexes.sql').write_text(INDEXES+'\n',encoding='utf-8');(out/09_occurrence_rls_optimization.sql').write_text(RLS+'\n',encoding='utf-8')
    report=['# Phase 7 performance evidence','',f"Fresh SQL load: {float(load['total_load_seconds']):.2f} seconds; {load['total_rows']} records.",'','| Patients | Query | Baseline ms | Optimized ms | Improvement % |','|---:|---|---:|---:|---:|']
    for n,variant,t in sorted(pairs):
        if variant!='baseline':continue
        b=float(pairs[n,variant,t]['median_ms']);o=float(pairs[n,'optimized',t]['median_ms']);report.append(f'| {n} | {t} | {b:.3f} | {o:.3f} | {(b-o)/b*100:.2f} |')
    report+=['','| Patients | Baseline MiB | Optimized MiB | Delta bytes |','|---:|---:|---:|---:|']
    for n in (750,1500,3000):
        b,o=[int(next(r['database_bytes'] for r in sizes if int(r['patients'])==n and r['variant']==x)) for x in ('baseline','optimized')];report.append(f'| {n} | {b/1048576:.2f} | {o/1048576:.2f} | {o-b} |')
    report+=['','Limitations: scratch writes omit application triggers/FKs; concurrency includes client startup; zero-row notification cases are not populated retrieval; local storage is not a Neon capacity guarantee. Prior runner stopped before regression. R1 requires team approval.']
    (out/'summary.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    try:
        import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt
        for t in sorted({r['test'] for r in rows}):
            fig,ax=plt.subplots()
            for variant in ('baseline','optimized'):ax.plot([750,1500,3000],[float(pairs[n,variant,t]['median_ms']) for n in (750,1500,3000)],marker='o',label=variant)
            ax.set(xlabel='Patients',ylabel='Median execution (ms)',title=t);ax.legend();fig.tight_layout();fig.savefig(out/(t+'.png'),dpi=150);plt.close(fig)
        for filename,x,y in [('concurrency.csv','connections','median_ms'),('storage.csv','patients','database_bytes')]:
            rr=read(evidence/filename);fig,ax=plt.subplots()
            for variant in (('baseline','optimized') if filename=='storage.csv' else (None,)):
                z=[r for r in rr if variant is None or r['variant']==variant];ax.plot([int(r[x]) for r in z],[float(r[y])/(1048576 if filename=='storage.csv' else 1) for r in z],marker='o',label=variant)
            ax.set(xlabel=x,ylabel='MiB' if filename=='storage.csv' else 'Median latency (ms)');
            if filename=='storage.csv':ax.legend()
            fig.tight_layout();fig.savefig(out/(filename+'.png'),dpi=150);plt.close(fig)
    except ImportError:print('matplotlib unavailable; report and CSV evidence remain available.')
    print('Reporting output:',out,flush=True)
    load_dotenv(ROOT/'.env');host=os.getenv('DB_HOST');port=os.getenv('DB_PORT')
    if host not in ('localhost','127.0.0.1','::1') or not port:raise RuntimeError('Expected local .env connection')
    mapping=subprocess.check_output(['docker','port','rutgers_postgresql','5432/tcp'],text=True)
    if not any(line.rsplit(':',1)[-1].strip()==port for line in mapping.splitlines()):raise RuntimeError('Local .env port does not match Docker mapping')
    if input('Stop API/workers and disconnect DBeaver. Confirm local synthetic clone only. Type YES: ')!='YES':return 1
    if sql('postgres',f"SELECT count(*) FROM pg_database WHERE datname='{TARGET}';")!='0':raise RuntimeError(f'{TARGET} already exists; refusing to overwrite or delete it')
    before=sql(SOURCE,"SELECT (SELECT count(*) FROM patient),(SELECT count(*) FROM vital_reading),(SELECT count(*) FROM scheduled_reading_occurrence);")
    if before!='3000|1175055|1236900':raise RuntimeError('Source data differs from benchmark')
    guard="SELECT count(*) FROM pg_roles WHERE rolname IN ('vitanex_patient','vitanex_clinician') AND NOT rolsuper AND NOT rolbypassrls;"
    if sql(SOURCE,guard)!='2':raise RuntimeError('Unsafe application roles')
    created=False;passed=False;cleaned=False
    try:
        docker('createdb','-U','postgres','-T',SOURCE,TARGET);created=True
        sql(TARGET,ddl)
        print('Optimized clone created. Starting existing regression runner; enter YES and admin password when prompted.',flush=True)
        rc=subprocess.call([sys.executable,str(ROOT/'tests/frontend/run_auth_ui.py'),'--backend-only','--source-database',TARGET],cwd=ROOT)
        passed=rc==0
        if not passed:raise RuntimeError(f'Regression runner exit {rc}')
    finally:
        try:
            if created:docker('dropdb','-U','postgres',TARGET);cleaned=True
        finally:
            unchanged=sql(SOURCE,"SELECT (SELECT count(*) FROM patient),(SELECT count(*) FROM vital_reading),(SELECT count(*) FROM scheduled_reading_occurrence);")==before
            (out/'completion_validation.json').write_text(json.dumps(dict(regression_passed=passed,clone_removed=cleaned,source_key_counts_unchanged=unchanged,sql_staged_only=True,rls_team_approval_pending=True),indent=2))
            print('Results:',out,flush=True)
    if not unchanged:raise RuntimeError('Source counts changed; investigate')
    print('Regression passed. Review staged SQL and obtain R1 approval before integrating setup_database.sql.')
    return 0
if __name__=='__main__':sys.exit(main())
