"""VitaNex reusable final Phase 7 local-only validation. Place in tests/performance.
Creates disposable clones; never changes source, Git or Neon.
"""
import argparse, csv, json, math, statistics, subprocess, sys, time, uuid, tempfile, shutil, os, secrets
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from query_catalog import CASES, CASE_CONTEXT
from run_performance_tests import role_sql, table_metrics

ROOT=Path(__file__).resolve().parents[2]
SOURCE='vitanex_latest_test'
FULL='vitanex_monitoring_validation'
INDEXES="""CREATE INDEX idx_notification_patient_delivered ON public.notification (recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_notification_clinician_delivered ON public.notification (recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_alert_rule_plan ON public.alert_rule (plan_id);
CREATE INDEX idx_followup_patient_open ON public.follow_up (patient_id, due_at DESC, followup_id DESC) WHERE status='OPEN';"""
R1="ALTER POLICY sel_scheduled_reading_occurrence ON public.scheduled_reading_occurrence USING (CASE current_setting('role')\n WHEN 'vitanex_patient' THEN public.vitanex_owner_scheduled_reading_occurrence(schedule_id) = public.vitanex_patient_identity()\n WHEN 'vitanex_clinician' THEN public.vitanex_is_assigned(public.vitanex_owner_scheduled_reading_occurrence(schedule_id))\n ELSE false END);"

# Child-first removal. All constraints and triggers remain enabled.
DELETE=[('notification','patient_id'),('clinical_note','patient_id'),('follow_up','patient_id'),('clinical_review','alert_id IN (SELECT alert_id FROM alert WHERE patient_id NOT IN (SELECT patient_id FROM keep_patient))'),('alert_evidence','alert_id IN (SELECT alert_id FROM alert WHERE patient_id NOT IN (SELECT patient_id FROM keep_patient))'),('alert_status_history','alert_id IN (SELECT alert_id FROM alert WHERE patient_id NOT IN (SELECT patient_id FROM keep_patient))'),('alert','patient_id'),('scheduled_reading_occurrence','schedule_id IN (SELECT s.schedule_id FROM monitoring_schedule s JOIN monitoring_plan p USING(plan_id) WHERE p.patient_id NOT IN (SELECT patient_id FROM keep_patient))'),('alert_rule','plan_id IN (SELECT plan_id FROM monitoring_plan WHERE patient_id NOT IN (SELECT patient_id FROM keep_patient))'),('monitoring_schedule','plan_id IN (SELECT plan_id FROM monitoring_plan WHERE patient_id NOT IN (SELECT patient_id FROM keep_patient))'),('monitoring_plan','patient_id')]
for t in ('reading_context','blood_pressure_detail','step_aggregate','sleep_session'):
    DELETE.append((t,'reading_id IN (SELECT reading_id FROM vital_reading WHERE patient_id NOT IN (SELECT patient_id FROM keep_patient))'))
DELETE += [('vital_reading','patient_id'),('device_status_history','device_id IN (SELECT device_id FROM device WHERE patient_id NOT IN (SELECT patient_id FROM keep_patient))'),('device','patient_id'),('user_account','patient_id'),('patient','patient_id')]

def decode(raw):
    d=json.JSONDecoder(); out=[]
    while raw.strip():
        raw=raw.lstrip(); v,n=d.raw_decode(raw); out.append(v); raw=raw[n:]
    return out

def stats(vals):
    return dict(median_ms=statistics.median(vals),p95_ms=sorted(vals)[math.ceil(.95*len(vals))-1],min_ms=min(vals),max_ms=max(vals))

def save(path,rows):
    if not rows:return
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)

def main():
    global SOURCE
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--confirm-local-synthetic',action='store_true',required=True)
    p.add_argument('--source',choices=['vitanex_latest_test','vitanex'],default=SOURCE)
    p.add_argument('--include-r1',action='store_true',help='Only after team approval')
    p.add_argument('--regression-only',action='store_true',help='Skip all performance stages; validate candidate on a baseline clone')
    p.add_argument('--fresh-load',action='store_true',help='Optional isolated fresh generation and load')
    p.add_argument('--scales',nargs='+',type=int,choices=[750,1500,3000],default=[3000])
    p.add_argument('--cases',nargs='+',choices=[c[0] for c in CASES])
    p.add_argument('--concurrency',action='store_true')
    p.add_argument('--runs',type=int,default=7,choices=range(3,31))
    p.add_argument('--container',default='rutgers_postgresql',choices=['rutgers_postgresql'])
    a=p.parse_args(); SOURCE=a.source
    if a.regression_only and (a.fresh_load or a.concurrency or a.cases):p.error('Regression-only cannot include benchmark stages')
    if 3000 not in a.scales or len(set(a.scales))!=len(a.scales):p.error('Scales must be unique and include 3000')
    if a.include_r1 and input('Team approved R1? Type APPROVED: ')!='APPROVED':raise SystemExit(1)
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    mapping=subprocess.check_output(['docker','port',a.container,'5432/tcp'],text=True)
    if os.getenv('DB_HOST') not in ('localhost','127.0.0.1','::1') or not any(x.rsplit(':',1)[-1].strip()==os.getenv('DB_PORT') for x in mapping.splitlines()):raise RuntimeError('Local .env must match Docker port')
    if input('Stop API/workers, disconnect DBeaver. Confirm local synthetic baseline only. Type YES: ')!='YES':raise SystemExit(1)
    selected=[c for c in CASES if not a.cases or c[0] in a.cases]
    out=ROOT/'performance_results'/('final_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));out.mkdir(parents=True)
    def docker(*args,inp=None):
        r=subprocess.run(['docker','exec','-i',a.container,*args],input=inp,text=True,encoding='utf-8',capture_output=True)
        if r.returncode:raise RuntimeError(r.stderr or r.stdout)
        return r.stdout.strip()
    def sql(db,q):return docker('psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,inp=q)
    def exists(db):return sql('postgres',f"SELECT count(*) FROM pg_database WHERE datname='{db}';")=='1'
    guard="""DO $$ BEGIN IF (SELECT count(*) FROM pg_roles WHERE rolname IN ('vitanex_patient','vitanex_clinician') AND NOT rolsuper AND NOT rolbypassrls)<>2 THEN RAISE EXCEPTION 'Unsafe roles'; END IF; IF NOT EXISTS (SELECT 1 FROM pg_proc WHERE oid='public.vitanex_can_see_patient(bigint)'::regprocedure AND proconfig @> ARRAY['search_path=pg_catalog, public, pg_temp']) THEN RAISE EXCEPTION 'Hardening missing'; END IF; END $$;"""
    sql(SOURCE,guard)
    counts=table_metrics(sql,SOURCE,out,'source_tables.csv')
    if counts.get('patient')!=3000 or counts.get('vital_reading',0)<1000000:raise RuntimeError('Expected original full synthetic dataset; review source drift')
    if exists(FULL):raise RuntimeError(f'{FULL} already exists; refusing to overwrite')
    if sql(SOURCE,"SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND indexname IN ('idx_notification_patient_delivered','idx_notification_clinician_delivered','idx_alert_rule_plan','idx_followup_patient_open');")!='0':raise RuntimeError('Source already optimized; need original baseline source')
    if sql(SOURCE,"SELECT count(*) FROM pg_policies WHERE tablename='scheduled_reading_occurrence' AND policyname='sel_scheduled_reading_occurrence' AND qual LIKE '%vitanex_can_see_patient%';")!='1':raise RuntimeError('Baseline policy drift')
    ddl=INDEXES+ ('\n'+R1 if a.include_r1 else '')
    (out/'selected_optimization.sql').write_text('BEGIN;\n'+ddl+'\nCOMMIT;\n',encoding='utf-8')
    rows=[];sizes=[];conc=[];writes=[];created=[];success=False; regression_passed=False
    (out/'run_config.json').write_text(json.dumps(vars(a),indent=2))
    with (out/'git_revision.txt').open('w') as f:
        subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,stdout=f,check=True)
        subprocess.run(['git','status','--short'],cwd=ROOT,stdout=f,check=True)
    def benchmark(db,n,variant):
        sig={}
        for ident,table,q,*_ in selected:
            q=q.strip().rstrip(';'); print(n,variant,ident,flush=True)
            raw=sql(db,"BEGIN READ ONLY; SET LOCAL statement_timeout='180s'; "+role_sql(ident)+('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q+';\n')*(a.runs+1)+"SELECT json_build_object('rows',count(*),'a',COALESCE(sum(hashtextextended(to_jsonb(q)::text,0)::numeric),0),'b',COALESCE(sum(hashtextextended(to_jsonb(q)::text,1)::numeric),0)) FROM ("+q+") q; ROLLBACK;")
            data=decode(raw);sig[ident]=data[-1];plans=[x[0] for x in data[1:-1]]
            if len(plans)!=a.runs:raise RuntimeError('Unexpected plan count')
            rows.append(dict(patients=n,variant=variant,test=ident,result_rows=sig[ident]['rows'],**stats([x['Execution Time'] for x in plans]),planning_ms=statistics.median(x['Planning Time'] for x in plans),shared_hits=statistics.median(x['Plan'].get('Shared Hit Blocks',0) for x in plans),shared_reads=statistics.median(x['Plan'].get('Shared Read Blocks',0) for x in plans)))
            (out/f'{n}_{variant}_{ident}.json').write_text(json.dumps(plans),encoding='utf-8');save(out/'scalability.csv',rows)
        return sig
    def storage(db,n,variant,prep):
        fn=f'tables_{n}_{variant}.csv';c=table_metrics(sql,db,out,fn)
        if c['patient']!=n:raise RuntimeError('Wrong subset size')
        sizes.append(dict(patients=n,variant=variant,vital_readings=c['vital_reading'],occurrences=c['scheduled_reading_occurrence'],total_rows=sum(c.values()),database_bytes=int(sql(db,'SELECT pg_database_size(current_database());')),preparation_seconds=prep));save(out/'storage.csv',sizes)
    def write_probe(db,n,variant):
        # Scratch table isolates index cost, not application trigger/FK throughput.
        for op in ('insert','update'):
            vals=[]; affected=[]
            for _ in range(a.runs+1):
                setup='CREATE TEMP TABLE seed AS SELECT * FROM public.notification ORDER BY notification_id LIMIT 1000; CREATE TEMP TABLE probe (LIKE public.notification INCLUDING INDEXES); '
                if op=='update':setup+='INSERT INTO probe OVERRIDING SYSTEM VALUE SELECT * FROM seed; '
                q='INSERT INTO probe OVERRIDING SYSTEM VALUE SELECT * FROM seed' if op=='insert' else "UPDATE probe SET status='SENT', sent_at=created_at, read_at=NULL WHERE status='PENDING'"
                d=decode(sql(db,"BEGIN; SET LOCAL statement_timeout='180s'; "+setup+'EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q+'; ROLLBACK;'))[0][0];vals.append(d['Execution Time']);affected.append(d['Plan']['Plans'][0]['Actual Rows'])
            writes.append(dict(patients=n,variant=variant,operation=op,rows_per_batch=statistics.median(affected[1:]),rows_per_second=statistics.median(1000*r/t for r,t in zip(affected[1:],vals[1:]) if t>0),**stats(vals[1:])));save(out/'write_probe.csv',writes)
    def fresh_load():
        name='vitanex_p7_load_'+uuid.uuid4().hex[:12]
        def host(*args, **kwargs):
            return subprocess.run(['docker',*args],check=True,**kwargs)
        image=host('inspect','--format','{{.Image}}',a.container,capture_output=True,text=True).stdout.strip()
        started=False
        with tempfile.TemporaryDirectory(prefix='vitanex_p7_') as tmp:
            work=Path(tmp)
            shutil.copytree(ROOT/'database',work/'database')
            shutil.copytree(ROOT/'data'/'generators',work/'data'/'generators')
            shutil.copytree(ROOT/'data'/'loaders',work/'data'/'loaders')
            env=dict(os.environ,PYTHONPATH=str(ROOT)+os.pathsep+os.environ.get('PYTHONPATH',''))
            t=time.perf_counter()
            with (out/'generation.log').open('w',encoding='utf-8') as log:
                commands = [
                    [sys.executable, '-m', 'data.generators.core_data'],
                    [sys.executable, '-c', 'from data.generators.generate_dataset import generate_dataset; print(generate_dataset())'],
                ]
                for command in commands:
                    subprocess.run(command,cwd=work,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
            import re
            loader_text=(work/'data/loaders/load_demo_data.sql').read_text(encoding='utf-8-sig')
            required=sorted(set(re.findall(r"FROM '([^']+\.csv)'",loader_text,re.IGNORECASE)))
            missing=[f for f in required if not (work/f).is_file() or (work/f).stat().st_size==0]
            if not required or missing:
                raise RuntimeError(f'CSV preflight failed: {missing}; see generation.log')
            print(f'CSV preflight passed: {len(required)} required files.')
            generation=time.perf_counter()-t
            try:
                host('run','-d','--name',name,'-e','POSTGRES_PASSWORD='+secrets.token_hex(24),image,capture_output=True);started=True
                for _ in range(90):
                    if subprocess.run(['docker','exec',name,'pg_isready','-U','postgres'],capture_output=True).returncode==0:break
                    time.sleep(1)
                else:raise RuntimeError('Fresh PostgreSQL container not ready')
                host('exec',name,'mkdir','-p','/phase7')
                host('cp',str(work)+os.sep+'.',name+':/phase7')
                host('exec',name,'createdb','-U','postgres','vitanex_fresh')
                def freshsql(db,q):
                    return host('exec','-i',name,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,input=q,text=True,encoding='utf-8',capture_output=True).stdout.strip()
                def runfile(file, *options):
                    t=time.perf_counter()
                    log_path=out/(Path(file).stem+'.log')
                    try:
                        with log_path.open('w',encoding='utf-8') as log:
                            host('exec','-w','/phase7',name,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d','vitanex_fresh',*options,'-f',file,stdout=log,stderr=subprocess.STDOUT)
                    except subprocess.CalledProcessError:
                        print('\n'.join(log_path.read_text(encoding='utf-8',errors='replace').splitlines()[-30:]),file=sys.stderr)
                        raise
                    return time.perf_counter()-t
                schema=runfile('database/setup_database.sql')
                t=time.perf_counter()
                # Current setup may already include the selected indexes and policy.
                existing=freshsql('vitanex_fresh',"SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND indexname IN ('idx_notification_patient_delivered','idx_notification_clinician_delivered','idx_alert_rule_plan','idx_followup_patient_open');")
                if existing=='0':freshsql('vitanex_fresh',INDEXES)
                elif existing!='4':raise RuntimeError('Partial optimization in fresh schema')
                policy=freshsql('vitanex_fresh',"SELECT qual FROM pg_policies WHERE tablename='scheduled_reading_occurrence' AND policyname='sel_scheduled_reading_occurrence';")
                if a.include_r1:freshsql('vitanex_fresh',R1)
                elif 'vitanex_can_see_patient' not in policy:raise RuntimeError('Fresh setup already includes R1; select approved R1 mode')
                optimization=time.perf_counter()-t
                with (work/'data/generated/clinician.csv').open(encoding='utf-8-sig',newline='') as f:
                    header=next(csv.reader(f))
                expected=['clinician_id','first_name','last_name','email']
                if header==expected+['created_at']: specialty='off'
                elif header==expected+['specialty','created_at']: specialty='on'
                else: raise RuntimeError(f'Unexpected clinician CSV header: {header!r}')
                core=runfile('data/loaders/load_demo_data.sql','-v','clinician_has_specialty='+specialty);clinical=runfile('data/generators/clinical_demo_data.sql')
                c=table_metrics(freshsql,'vitanex_fresh',out,'fresh_tables.csv')
                if c.get('vital_reading',0)<1000000 or len(c)!=22:raise RuntimeError('Fresh load failed required scale')
                save(out/'fresh_loading.csv',[dict(generation_seconds=generation,schema_seconds=schema,optimization_seconds=optimization,core_load_seconds=core,clinical_load_seconds=clinical,total_load_seconds=core+clinical,total_rows=sum(c.values()),database_bytes=int(freshsql('vitanex_fresh','SELECT pg_database_size(current_database());')))])
            finally:
                if started:host('rm','-f','-v',name,capture_output=True)
    def distribution(db):
        queries={
          'readings_per_patient': "SELECT p.patient_id,count(v.reading_id) AS readings FROM patient p LEFT JOIN vital_reading v USING(patient_id) GROUP BY p.patient_id ORDER BY p.patient_id",
          'hourly': "SELECT extract(hour FROM recorded_at AT TIME ZONE 'UTC')::int AS hour,count(*) AS readings FROM vital_reading GROUP BY 1 ORDER BY 1",
          'daily': "SELECT (recorded_at AT TIME ZONE 'UTC')::date AS day,count(*) AS readings FROM vital_reading GROUP BY 1 ORDER BY 1",
          'vital_types': "SELECT vital_type_id,count(*) AS readings FROM vital_reading GROUP BY 1 ORDER BY 1",
          'alerts_per_patient': "SELECT p.patient_id,count(a.alert_id) AS alerts FROM patient p LEFT JOIN alert a USING(patient_id) GROUP BY p.patient_id ORDER BY 1",
          'notifications_per_patient': "SELECT p.patient_id,count(n.notification_id) AS notifications FROM patient p LEFT JOIN notification n USING(patient_id) GROUP BY p.patient_id ORDER BY 1"}
        for label,q in queries.items():
            data=sql(db,"BEGIN READ ONLY; SELECT row_to_json(x) FROM ("+q+") x; ROLLBACK;")
            save(out/(label+'.csv'),[json.loads(line) for line in data.splitlines()])
        vals=[int(r['readings']) for r in csv.DictReader((out/'readings_per_patient.csv').open())]
        save(out/'distribution_summary.csv',[dict(patients=len(vals),minimum=min(vals),median=statistics.median(vals),maximum=max(vals),p95=sorted(vals)[math.ceil(.95*len(vals))-1],top_10_percent_share=sum(sorted(vals,reverse=True)[:math.ceil(.1*len(vals))])/sum(vals))])
    def charts():
        try:import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt
        except ImportError:
            (out/'charts_not_generated.txt').write_text('Install matplotlib to generate charts; CSV evidence is available.');return
        for ident in sorted({r['test'] for r in rows}):
            fig,ax=plt.subplots()
            for v in ('baseline','optimized'):
                rr=[r for r in rows if r['test']==ident and r['variant']==v];ax.plot([r['patients'] for r in rr],[r['median_ms'] for r in rr],marker='o',label=v)
            ax.set(xlabel='Patients',ylabel='Median execution (ms)',title=ident);ax.legend();fig.tight_layout();fig.savefig(out/(ident+'_scale.png'),dpi=150);plt.close(fig)
        for label,x,y in [('hourly','hour','readings'),('daily','day','readings'),('concurrency','connections','median_ms')]:
            if not (out/(label+'.csv')).exists():continue
            rr=list(csv.DictReader((out/(label+'.csv')).open()));fig,ax=plt.subplots();ax.bar([r[x] for r in rr],[float(r[y]) for r in rr]);ax.set(xlabel=x,ylabel=y);ax.tick_params(axis='x',rotation=45);fig.tight_layout();fig.savefig(out/(label+'.png'),dpi=150);plt.close(fig)
        fig,ax=plt.subplots();rr=[r for r in sizes if r['variant']=='optimized'];ax.plot([r['patients'] for r in rr],[r['database_bytes']/1048576 for r in rr],marker='o');ax.set(xlabel='Patients',ylabel='Database MiB');fig.tight_layout();fig.savefig(out/'storage_growth.png',dpi=150);plt.close(fig)
    def projection():
        # Scenario, not forecast: assume historical 16-day fact volume repeats.
        rr=list(csv.DictReader((out/'tables_3000_optimized.csv').open()))
        fact={'vital_reading','reading_context','blood_pressure_detail','step_aggregate','sleep_session','scheduled_reading_occurrence'}
        daily=sum(int(r['total_bytes']) for r in rr if r['table'] in fact)/16
        current=next(r['database_bytes'] for r in sizes if r['patients']==3000 and r['variant']=='optimized')
        save(out/'storage_projection.csv',[dict(assumed_days=16,current_bytes=current,daily_growth_bytes=round(daily),monthly_growth_bytes=round(daily*30),yearly_growth_bytes=round(daily*365),reference_capacity_bytes=1000000000,days_to_reference_capacity=max(0,(1000000000-current)/daily))])
    try:
        if a.fresh_load:fresh_load()
        if a.regression_only:
            docker('createdb','-U','postgres','-T',SOURCE,FULL);created.append(FULL)
            sql(FULL,'BEGIN; '+ddl+' COMMIT;')
        for n in ([] if a.regression_only else sorted(a.scales)):
            db=FULL if n==3000 else 'vitanex_p7_'+uuid.uuid4().hex[:12]
            start=time.perf_counter();docker('createdb','-U','postgres','-T',SOURCE,db);created.append(db)
            if n<3000:
                # Keep benchmark identities and distribute sample across clinicians.
                # Rank within clinician, then interleave; preserve patient 1 and 4.
                keep=f"CREATE TEMP TABLE keep_patient AS SELECT patient_id FROM patient ORDER BY CASE WHEN patient_id IN (1,4) THEN 0 ELSE 1 END, row_number() OVER (PARTITION BY clinician_id ORDER BY patient_id), patient_id LIMIT {n};"
                deletes='\n'.join(f'DELETE FROM public.{t} WHERE '+(f'{pred} NOT IN (SELECT patient_id FROM keep_patient)' if pred=='patient_id' else pred)+';' for t,pred in DELETE)
                sql(db,"BEGIN; SET LOCAL statement_timeout='900s'; SET CONSTRAINTS ALL DEFERRED; "+keep+deletes+'COMMIT;')
                sql(db,'VACUUM FULL ANALYZE;')
            else:sql(db,'ANALYZE;')
            prep=time.perf_counter()-start;storage(db,n,'baseline',prep);b=benchmark(db,n,'baseline');write_probe(db,n,'baseline')
            start=time.perf_counter();sql(db,"BEGIN; SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='180s'; "+ddl+'COMMIT;');sql(db,'ANALYZE;');storage(db,n,'optimized',time.perf_counter()-start);o=benchmark(db,n,'optimized');write_probe(db,n,'optimized')
            if b!=o:raise RuntimeError(f'Result fingerprint mismatch at {n} patients')
            if n<3000:docker('dropdb','-U','postgres',db);created.remove(db)
        if not a.regression_only:distribution(FULL)
        q=next(q for i,t,q,*_ in CASES if i=='PERF-01').strip().rstrip(';')
        for workers in ((1,5,10,25,50) if a.concurrency else ()):
            def one(_):
                t=time.perf_counter();sql(FULL,"BEGIN READ ONLY; SET LOCAL statement_timeout='60s'; "+role_sql('PERF-01')+q+'; COMMIT;');return (time.perf_counter()-t)*1000
            start=time.perf_counter();requests=max(2*workers,a.runs)
            with ThreadPoolExecutor(max_workers=workers) as pool:vals=list(pool.map(one,range(requests)))
            conc.append(dict(connections=workers,requests=requests,throughput_per_second=requests/(time.perf_counter()-start),**stats(vals)));save(out/'concurrency.csv',conc)
        # Existing runner prompts for local admin password; no credential capture.
        print('Starting regression suite; respond to its local-only confirmation and password prompts.',flush=True)
        subprocess.run([sys.executable,str(ROOT/'tests/frontend/run_auth_ui.py'),'--backend-only','--source-database',FULL],cwd=ROOT,check=True)
        regression_passed=True
        if not a.regression_only:
            projection()
            charts()
        report=['# Phase 7 final local validation','',f'R1 included: {a.include_r1}. Regression runner exit: 0.','', '| Patients | Baseline bytes | Optimized bytes | Queries faster |','|---:|---:|---:|---:|']
        for n in ([] if a.regression_only else sorted(a.scales)):
            b={r['test']:r['median_ms'] for r in rows if r['patients']==n and r['variant']=='baseline'};o={r['test']:r['median_ms'] for r in rows if r['patients']==n and r['variant']=='optimized'}
            z=[r['database_bytes'] for r in sizes if r['patients']==n];report.append(f'| {n} | {z[0]} | {z[1]} | {sum(o[k]<v for k,v in b.items())}/{len(b)} |')
        report += ['', 'All baseline/optimized fingerprints matched within each scale. See CSVs and JSON plans for details. Subsets retain clinician accounts; preparation times are clone/subset times, not fresh data loading. Scratch writes isolate index overhead. Concurrency includes client startup. No cloud storage guarantee. Review before merging.']
        (out/'summary.md').write_text('\n'.join(report),encoding='utf-8')
        success=True
    finally:
        for db in reversed(created):
            try:docker('dropdb','-U','postgres',db)
            except Exception as e:print('Cleanup failed for',db,e,file=sys.stderr);success=False
        (out/'validation.json').write_text(json.dumps(dict(completed=success,regression_passed=regression_passed,rls_candidate=a.include_r1,measured_executions=len(rows)*a.runs,source_unchanged=table_metrics(sql,SOURCE,out,'source_after.csv')==counts,notes='Fresh generator and load timings are in fresh_loading.csv; subset preparation is separate. Scratch writes exclude application triggers/FKs. Concurrency includes Docker/psql startup. No Git or cloud changes.'),indent=2),encoding='utf-8')
        print('Results:',out,flush=True)
    if not success or not json.loads((out/'validation.json').read_text())['source_unchanged']:raise SystemExit(1)
if __name__=='__main__':main()
