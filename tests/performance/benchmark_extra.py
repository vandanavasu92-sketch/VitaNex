"""Additional isolated benchmarks; standard library only."""
import argparse, concurrent.futures, csv, json, math, os, statistics, subprocess, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
from run_performance_tests import DB, CASES, role_sql

def summary(values):
    s=sorted(values)
    return dict(samples=len(s), min_ms=min(s), median_ms=statistics.median(s), max_ms=max(s), p95_ms=s[math.ceil(.95*len(s))-1])

def sql(container, query):
    guard="DO $$ BEGIN IF current_database() <> 'vitanex_performance_test' THEN RAISE EXCEPTION 'Wrong database'; END IF; END $$;\n"
    p=subprocess.run(['docker','exec','-i',container,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d',DB],input=guard+query,text=True,capture_output=True,check=True)
    return p.stdout.strip()

def decode(raw):
    d=json.JSONDecoder(); out=[]
    while raw.strip():
        raw=raw.lstrip(); x,n=d.raw_decode(raw); out.append(x); raw=raw[n:]
    return out

def plans(container, setup, query, runs):
    raw=sql(container,"BEGIN; SET LOCAL statement_timeout='180s'; SET LOCAL lock_timeout='5s';\n"+setup+'\n'+('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+query+';\n')*(runs+1)+'ROLLBACK;')
    return [x[0] for x in decode(raw)][1:]

def write_tests(a):
    # Scratch tables intentionally omit application triggers/FKs; isolates index maintenance cost.
    rows=[]
    for variant,ddl in [('heap',''),('single','CREATE INDEX ON perf_write(patient_id);'),('composite','CREATE INDEX ON perf_write(patient_id, recorded_at DESC, reading_id DESC);')]:
        for op,q in [('insert','INSERT INTO perf_write SELECT * FROM perf_seed'),('update','UPDATE perf_write SET recorded_at=recorded_at + interval \'1 second\' WHERE reading_id IN (SELECT reading_id FROM perf_seed LIMIT 1000)')]:
            timings=[]
            for i in range(a.runs+1):
                setup='CREATE TEMP TABLE perf_seed AS SELECT * FROM public.vital_reading ORDER BY reading_id LIMIT 10000; CREATE TEMP TABLE perf_write (LIKE public.vital_reading); '+ddl
                if op=='update': setup+=' INSERT INTO perf_write SELECT * FROM perf_seed;'
                raw=sql(a.container,"BEGIN; SET LOCAL statement_timeout='180s'; "+setup+' EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q+'; ROLLBACK;')
                timings.append(decode(raw)[0][0]['Execution Time'])
            rows.append(dict(variant=variant,operation=op,**summary(timings[1:])))
    return rows

def mixed_tests(a):
    rows = []

    for recipient in (
        'recipient_patient_id',
        'recipient_clinician_id'
    ):
        for workload in ('all_pending', 'mixed'):

            variants = [
                ('heap', ''),
                (
                    'single',
                    f'CREATE INDEX ON perf_notice({recipient});'
                ),
                (
                    'composite',
                    f'CREATE INDEX ON perf_notice('
                    f'{recipient}, sent_at DESC NULLS LAST, '
                    f'notification_id DESC);'
                ),
                (
                    'partial',
                    f"CREATE INDEX ON perf_notice("
                    f"{recipient}, sent_at DESC NULLS LAST, "
                    f"notification_id DESC) "
                    f"WHERE status IN ('SENT','READ');"
                )
            ]

            for variant, ddl in variants:

                setup = (
                    'CREATE TEMP TABLE perf_notice AS '
                    'SELECT * FROM public.notification; '
                )

                if workload == 'all_pending':
                    setup += """
                        UPDATE perf_notice
                        SET status = 'PENDING',
                            sent_at = NULL,
                            read_at = NULL;
                    """

                else:
                    setup += """
                        UPDATE perf_notice
                        SET status = CASE
                                WHEN notification_id % 10 < 2
                                    THEN 'PENDING'
                                WHEN notification_id % 10 < 4
                                    THEN 'SENT'
                                ELSE 'READ'
                            END,
                            sent_at = CASE
                                WHEN notification_id % 10 < 2
                                    THEN NULL
                                ELSE created_at + interval '1 minute'
                            END,
                            read_at = CASE
                                WHEN notification_id % 10 >= 4
                                    THEN created_at + interval '6 minutes'
                                ELSE NULL
                            END;
                    """

                setup += ddl + ' ANALYZE perf_notice;'

                q = f"""
                    SELECT *
                    FROM perf_notice
                    WHERE {recipient} = 1
                      AND status IN ('SENT','READ')
                    ORDER BY sent_at DESC NULLS LAST,
                             notification_id DESC
                    LIMIT 100
                """

                p = plans(
                    a.container,
                    setup,
                    q,
                    a.runs
                )

                expected_rows = (
                    0 if workload == 'all_pending'
                    else 10 if recipient == 'recipient_patient_id'
                    else 71
                )

                if any(
                    x['Plan']['Actual Rows'] != expected_rows
                    for x in p
                ):
                    raise RuntimeError(
                        f'Unexpected row count: '
                        f'{recipient}/{workload}/{variant}'
                    )

                rows.append(dict(
                    recipient=recipient,
                    workload=workload,
                    variant=variant,
                    rows=p[0]['Plan']['Actual Rows'],
                    **summary([
                        x['Execution Time'] for x in p
                    ])
                ))

    return rows

def concurrent_tests(a):
    # Each request starts a Docker/psql process; measured wall latency includes startup.
    q=CASES[0][2]; rows=[]
    for workers in a.connections:
        def one(_):
            start=time.perf_counter(); sql(a.container,'BEGIN READ ONLY; SET LOCAL statement_timeout=\'60s\'; '+role_sql('PERF-01')+q+'; COMMIT;'); return (time.perf_counter()-start)*1000
        n=max(workers*2,a.runs); start=time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool: values=list(pool.map(one,range(n)))
        rows.append(dict(connections=workers,throughput_per_second=n/(time.perf_counter()-start),**summary(values)))
    return rows

def rls_tests(a):
    # Explicit reviewed SQL fixture: role, session context and authorized query, plus expected count.
    cfg=json.loads(Path(a.config).read_text(encoding='utf-8')); rows=[]
    for case in cfg['cases']:
        role=case['role']
        if role not in ('vitanex_patient','vitanex_clinician','vitanex_service'): raise ValueError('Unsupported role')
        # Trusted local config only. Verify role does not bypass RLS and target table is subject to RLS.
        setup=f'SET LOCAL ROLE {role}; '+case['context_sql']+'; '
        check=sql(a.container,'BEGIN READ ONLY; '+setup+"SELECT json_build_object('bypass',(SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname=current_user),'active',row_security_active("+"'public."+case['table'].replace("'","''")+"'::regclass)); ROLLBACK;")
        flags=json.loads(check)
        if flags['bypass'] or not flags['active']: raise RuntimeError('RLS not active: '+case['name'])
        raw=sql(a.container,'BEGIN READ ONLY; '+setup+'SELECT count(*) FROM ('+case['query']+') q; ROLLBACK;')
        if int(raw)!=case['expected_rows']: raise RuntimeError('Unexpected RLS result: '+case['name'])
        p=plans(a.container,setup,case['query'],a.runs)
        rows.append(dict(name=case['name'],role=role,expected_rows=case['expected_rows'],**summary([x['Execution Time'] for x in p])))
    return rows

def api_tests(a):
    cfg=json.loads(Path(a.config).read_text(encoding='utf-8')); base=cfg['base_url'].rstrip('/'); u=urlsplit(base)
    if u.scheme!='http' or u.hostname not in ('127.0.0.1','localhost') or u.username or u.password: raise ValueError('Local HTTP API only')
    from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): return None
    rows=[]
    for case in cfg['cases']:
        path=case['path']; token=os.environ[case['token_env']]
        if not path.startswith('/') or path.startswith('//'): raise ValueError('Relative API path required')
        for workers in a.connections:
            def one(_):
                start=time.perf_counter()
                try:
                    with build_opener(ProxyHandler({}),NoRedirect()).open(Request(base+path,headers={'Authorization':'Bearer '+token}),timeout=30) as resp:
                        resp.read(); ok=resp.status==case.get('expected_status',200)
                except Exception: ok=False
                return (time.perf_counter()-start)*1000,ok
            n=max(workers*2,a.runs); start=time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool: result=list(pool.map(one,range(n)))
            good=[v for v,ok in result if ok]; rows.append(dict(name=case['name'],connections=workers,requests=n,errors=n-len(good),throughput_per_second=n/(time.perf_counter()-start),**(summary(good) if good else {})))
    return rows

def main():
    p=argparse.ArgumentParser(); p.add_argument('mode',choices=['write','mixed','concurrent','rls','api']); p.add_argument('--confirm-local-synthetic',action='store_true',required=True); p.add_argument('--container',default='rutgers_postgresql'); p.add_argument('--runs',type=int,default=7); p.add_argument('--connections',type=int,nargs='+',default=[1,5,10,25,50]); p.add_argument('--config'); p.add_argument('--output',required=True); a=p.parse_args()
    if a.runs<3 or any(x<1 or x>50 for x in a.connections): p.error('Invalid runs/connections')
    if a.mode in ('rls','api') and not a.config: p.error('Reviewed config required')
    rows={'write':write_tests,'mixed':mixed_tests,'concurrent':concurrent_tests,'rls':rls_tests,'api':api_tests}[a.mode](a)
    out=Path(a.output); out.mkdir(parents=True,exist_ok=True)
    if not rows: raise RuntimeError('No results')
    with (out/(a.mode+'.csv')).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r))); w.writeheader(); w.writerows(rows)
    if a.mode=='api' and any(r['errors'] for r in rows): raise SystemExit('API errors recorded; see CSV')
if __name__=='__main__': main()
