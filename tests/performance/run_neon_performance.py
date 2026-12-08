"""VitaNex cloud read-only benchmark. Run from tests/performance with psycopg 3.
Uses existing query_catalog.py. Never runs migrations, workers or ANALYZE alone.
"""
import argparse, csv, hashlib, json, os, re, statistics, time, getpass
from pathlib import Path
from datetime import datetime, timezone
from query_catalog import CASES, CASE_CONTEXT

DEFAULT = ['PERF-03','PERF-04','PERF-06','PERF-07','PERF-10','PERF-11','PERF-12','PERF-17']
INDEXES = {'idx_notification_patient_delivered','idx_notification_clinician_delivered','idx_alert_rule_plan','idx_followup_patient_open'}
PRODUCTION_HOST = 'ep-billowing-pine-beej572t.c-9.us-east-2.aws.neon.tech'

def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str), encoding='utf-8')

def csv_save(path, rows):
    if rows:
        with path.open('w', newline='', encoding='utf-8') as f:
            w=csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--confirm-neon-read-only',action='store_true',required=True)
    p.add_argument('--benchmark-host', required=True, help='Exact direct hostname of the temporary Neon branch')
    p.add_argument('--stage',choices=['inspect','baseline','optimized'],required=True)
    p.add_argument('--runs',type=int,default=7)
    p.add_argument('--cases',nargs='+',choices=DEFAULT,default=DEFAULT)
    p.add_argument('--patient-id',type=int,default=274)
    p.add_argument('--clinician-id',type=int,default=34)
    p.add_argument('--baseline-dir',type=Path)
    a=p.parse_args()
    if not 3<=a.runs<=10 or min(a.patient_id,a.clinician_id)<1: p.error('Invalid runs or identities')
    if a.stage=='optimized' and not a.baseline_dir: p.error('Provide --baseline-dir')
    if a.baseline_dir and a.stage!='optimized': p.error('--baseline-dir is for optimized stage')
    import psycopg
    from psycopg import sql
    host=a.benchmark_host.strip().lower()
    if not re.fullmatch(r'ep-[a-z0-9-]+(?:\.[a-z0-9-]+)+\.neon\.tech',host) or '-pooler' in host or host==PRODUCTION_HOST:
        p.error('Provide a temporary direct Neon branch hostname, not the production endpoint')
    if os.getenv('DB_HOST')!=host or os.getenv('DB_NAME')!='vitanex' or os.getenv('DB_API_USER')!='vitanex_api' or os.getenv('DB_PORT','5432')!='5432':
        p.error('Set the approved direct Neon host, database, API user and port in the terminal; no .env is loaded')
    if os.getenv('PGSSLMODE')!='verify-full' or os.getenv('PGCHANNELBINDING')!='require' or not os.getenv('PGSSLROOTCERT'):
        p.error('Configure verify-full, trusted CA and required channel binding first')
    password=os.getenv('DB_API_PASSWORD') or getpass.getpass('Neon API password: ')
    out=Path('performance_results')/('neon_'+a.stage+'_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); out.mkdir(parents=True)
    rows=[]; meta={'stage':a.stage,'completed':False,'patient_id':a.patient_id,'clinician_id':a.clinician_id,'runs':a.runs,'cases':a.cases,'target_host':host,'database':os.environ['DB_NAME'],'api_user':os.environ['DB_API_USER']}
    save(out/'validation.json',meta)
    print('Benchmark target:',host,flush=True)
    start=time.perf_counter()
    with psycopg.connect(host=host,port=5432,dbname='vitanex',user='vitanex_api',password=password,sslmode='verify-full',sslrootcert=os.environ['PGSSLROOTCERT'],channel_binding='require',connect_timeout=15,autocommit=True,options='-c default_transaction_read_only=on') as conn:
        meta['connection_ms']=round((time.perf_counter()-start)*1000,3)
        def begin():
            conn.execute('BEGIN READ ONLY'); conn.execute("SET LOCAL statement_timeout='30s'"); conn.execute("SET LOCAL lock_timeout='3s'"); conn.execute("SET LOCAL TIME ZONE 'UTC'"); conn.execute('SET LOCAL search_path=pg_catalog,public,pg_temp')
            assert conn.execute('SHOW transaction_read_only').fetchone()[0]=='on'
        def role(r,i):
            conn.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier('vitanex_'+r)))
            for k in ('patient','clinician'):
                conn.execute('SELECT set_config(%s,%s,true)',('app.'+k+'_id',str(i) if k==r else ''))
            if conn.execute('SELECT current_user').fetchone()[0]!='vitanex_'+r: raise RuntimeError('Wrong role')
        begin()
        try:
            meta['server']=list(conn.execute('SELECT current_database(), current_user, version()').fetchone())
            ix=dict(conn.execute("SELECT indexname,indexdef FROM pg_indexes WHERE schemaname='public' AND indexname=ANY(%s)",(list(INDEXES),)).fetchall())
            policy=conn.execute("SELECT qual FROM pg_policies WHERE schemaname='public' AND tablename='scheduled_reading_occurrence' AND policyname='sel_scheduled_reading_occurrence'").fetchone()
            if not policy: raise RuntimeError('Expected occurrence policy missing')
            qual=policy[0] or ''; r1=all(x in qual for x in ('CASE','vitanex_patient_identity','vitanex_is_assigned','vitanex_owner_scheduled_reading_occurrence')) and 'vitanex_can_see_patient' not in qual
            old='vitanex_can_see_patient' in qual and 'vitanex_owner_scheduled_reading_occurrence' in qual
            state='optimized' if set(ix)==INDEXES and r1 else 'baseline' if not ix and old else 'mixed_or_unknown'
            meta.update(schema_state=state,indexes=ix,occurrence_policy=qual)
            print('Detected schema:',state,flush=True); save(out/'validation.json',meta)
            if a.stage!='inspect' and state!=a.stage: raise RuntimeError('Schema state does not match requested stage')
            tables=conn.execute("SELECT relname,n_live_tup,pg_table_size(relid),pg_indexes_size(relid),pg_total_relation_size(relid) FROM pg_stat_user_tables WHERE schemaname='public' ORDER BY relname").fetchall()
            csv_save(out/'tables.csv',[dict(table=t,estimated_rows=n,table_bytes=b,index_bytes=i,total_bytes=z) for t,n,b,i,z in tables])
        finally: conn.execute('ROLLBACK')
        if a.stage=='inspect':
            meta['completed']=True; save(out/'validation.json',meta); print(out); return
        baseline=None
        if a.baseline_dir:
            baseline=json.loads((a.baseline_dir/'validation.json').read_text(encoding='utf-8'))
            if not baseline.get('completed') or baseline.get('stage')!='baseline' or any(baseline.get(k)!=meta[k] for k in ('patient_id','clinician_id','runs','cases','target_host','database','api_user','server')): raise RuntimeError('Incompatible baseline')
        # Confirm assigned demo patient under clinician RLS, and patient identity under patient RLS.
        for r,i in [('patient',a.patient_id),('clinician',a.clinician_id)]:
            begin()
            try:
                role(r,i)
                if not conn.execute("SELECT row_security_active('public.patient'::regclass)").fetchone()[0]: raise RuntimeError('Patient RLS inactive')
                if not conn.execute('SELECT EXISTS(SELECT 1 FROM public.patient WHERE patient_id=%s AND clinician_id=%s)',(a.patient_id,a.clinician_id)).fetchone()[0]: raise RuntimeError('Demo assignment not visible')
                if r=='patient' and conn.execute('SELECT EXISTS(SELECT 1 FROM public.patient WHERE patient_id<>%s)',(a.patient_id,)).fetchone()[0]: raise RuntimeError('Foreign patient visible')
                if r=='clinician' and conn.execute('SELECT EXISTS(SELECT 1 FROM public.patient WHERE clinician_id IS DISTINCT FROM %s)',(i,)).fetchone()[0]: raise RuntimeError('Foreign clinician patient visible')
            finally: conn.execute('ROLLBACK')
        for ident,table,q,*_ in CASES:
            if ident not in a.cases: continue
            ctx=CASE_CONTEXT[ident]; r=ctx['role']; i=a.patient_id if r=='patient' else a.clinician_id
            # Explicit fixture substitutions only, preserving query shape and historical window.
            q=re.sub(r'(\b(?:recipient_patient_id|patient_id)\s*=\s*)(?:1|4)\b',lambda m:m[1]+str(a.patient_id),q)
            q=re.sub(r'(\b(?:recipient_clinician_id|clinician_id)\s*=\s*)1\b',lambda m:m[1]+str(a.clinician_id),q)
            if ident=='PERF-12': q=q.replace('(1::bigint IS NULL','('+str(a.patient_id)+'::bigint IS NULL')
            q=q.strip().rstrip(';')
            if r not in ('patient','clinician') or not re.match(r'^(SELECT|WITH)\b',q,re.I) or ';' in q: raise RuntimeError('Unexpected query shape')
            digest=hashlib.sha256(q.encode()).hexdigest()
            if baseline and baseline['query_hashes'].get(ident)!=digest: raise RuntimeError('Query changed: '+ident)
            meta.setdefault('query_hashes',{})[ident]=digest
            begin()
            try:
                role(r,i)
                if not conn.execute('SELECT row_security_active(%s::regclass)',('public.'+table,)).fetchone()[0]: raise RuntimeError('RLS inactive: '+ident)
                plans=[]; wall=[]
                for j in range(a.runs+1):
                    t=time.perf_counter(); plan=conn.execute('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q).fetchone()[0][0]; elapsed=(time.perf_counter()-t)*1000
                    if j: plans.append(plan); wall.append(elapsed)
                signature=conn.execute("SELECT count(*),coalesce(sum(hashtextextended(to_jsonb(q)::text,0)::numeric),0),coalesce(sum(hashtextextended(to_jsonb(q)::text,1)::numeric),0) FROM ("+q+") q").fetchone()
                times=[x['Execution Time'] for x in plans]
                rows.append(dict(test=ident,role=r,identity=i,result_rows=signature[0],result_digest=f'{signature[1]}:{signature[2]}',median_ms=statistics.median(times),min_ms=min(times),max_ms=max(times),median_explain_roundtrip_ms=statistics.median(wall),median_planning_ms=statistics.median(x['Planning Time'] for x in plans),median_shared_hit=statistics.median(x['Plan'].get('Shared Hit Blocks',0) for x in plans),median_shared_read=statistics.median(x['Plan'].get('Shared Read Blocks',0) for x in plans)))
                save(out/(ident+'_plans.json'),plans); csv_save(out/'measurements.csv',rows)
                print(ident, 'rows=',signature[0], 'median ms=',round(statistics.median(times),3),flush=True)
                if not signature[0]: print('WARNING: empty result; limited performance evidence',flush=True)
            finally: conn.execute('ROLLBACK')
        if baseline:
            with (a.baseline_dir/'measurements.csv').open(encoding='utf-8') as f: oldrows={r['test']:r for r in csv.DictReader(f)}
            comparison=[]
            for r in rows:
                b=oldrows[r['test']]; same=b['result_digest']==r['result_digest'] and int(b['result_rows'])==r['result_rows']; before=float(b['median_ms'])
                comparison.append(dict(test=r['test'],baseline_ms=before,optimized_ms=r['median_ms'],result_equivalent=same,result_rows=r['result_rows'],improvement_pct=round(100*(before-r['median_ms'])/before,2) if same and before and r['result_rows'] else ''))
            csv_save(out/'comparison.csv',comparison)
            meta['all_results_equivalent']=all(r['result_equivalent'] for r in comparison)
        if set(r['test'] for r in rows)!=set(a.cases): raise RuntimeError('Missing benchmark cases')
        meta['completed']=True; meta['limitations']='Estimated table counts; schema detection is structural, not exact DDL certification; limited patient-table isolation probes; no worker queries or API timing; live data may change.'
        save(out/'validation.json',meta); print('Completed:',out)

if __name__=='__main__': main()
