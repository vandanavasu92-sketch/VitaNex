"""Local synthetic VitaNex benchmark. Python 3.10+, Docker, PostgreSQL 14+.
No credentials stored. Run only after integrating and testing latest code.
"""
import argparse, csv, json, statistics, subprocess, sys
from pathlib import Path
from datetime import datetime, timezone

DB = 'vitanex_performance_test'
SOURCE = 'vitanex'
from query_catalog import CASES, CASE_CONTEXT

def role_sql(ident):
    ctx = CASE_CONTEXT[ident]
    role = ctx["role"]
    identity = ctx["identity"]
    setup = f"SET LOCAL ROLE vitanex_{role}; SET LOCAL TIME ZONE 'UTC';\n"
    if role in ("patient", "clinician"):
        other = "clinician" if role == "patient" else "patient"
        setup += f"SET LOCAL app.{role}_id = '{identity}'; SET LOCAL app.{other}_id = '';\n"
        setup += f"""DO $$ BEGIN
            IF NOT row_security_active('public.{next(t for i,t,*_ in CASES if i==ident)}'::regclass)
            THEN RAISE EXCEPTION 'RLS inactive'; END IF;
            END $$;\n"""
    return setup

def table_metrics(sql, db, out, filename):
    # psql generates exact per-table count and byte-size queries, never row contents.
    query = """BEGIN READ ONLY;
SELECT format('SELECT json_build_object(''table'', %L, ''rows'', count(*),
 ''table_bytes'', pg_table_size(%L::regclass), ''index_bytes'', pg_indexes_size(%L::regclass),
 ''total_bytes'', pg_total_relation_size(%L::regclass)) FROM %I.%I;',
 relname, format('%I.%I',schemaname,relname), format('%I.%I',schemaname,relname),
 format('%I.%I',schemaname,relname), schemaname, relname)
FROM pg_stat_user_tables WHERE schemaname='public' ORDER BY relname
\\gexec
COMMIT;"""
    rows = [json.loads(line) for line in sql(db, query).splitlines() if line.strip()]
    with (out / filename).open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["table","rows","table_bytes","index_bytes","total_bytes"])
        writer.writeheader(); writer.writerows(rows)
    return {r["table"]:r["rows"] for r in rows}

def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument('--container',default='rutgers_postgresql'); p.add_argument('--source',default=SOURCE,help='Local synthetic DB in the selected Docker container'); p.add_argument('--runs',type=int,default=7); p.add_argument('--prepare',action='store_true',help='Create fresh clone; refuses existing target'); p.add_argument('--confirm-local-synthetic',action='store_true',required=True); p.add_argument('--reuse-verified-clone',action='store_true'); p.add_argument('--audit-only',action='store_true'); p.add_argument('--output',default='performance_results'); p.add_argument('--exact-output',action='store_true',help='Write directly into a new output directory'); p.add_argument('--cases', nargs='+', choices=[case[0] for case in CASES]); a=p.parse_args()
 if not __import__('re').fullmatch(r'vitanex(?:_[A-Za-z0-9_]+)?',a.source) or a.source==DB: p.error('Source must be a separate local VitaNex database')
 if a.runs<3: p.error('--runs must be >= 3')
 def docker(*args, input=None):
  return subprocess.run(['docker','exec','-i',a.container,*args],input=input,text=True,encoding='utf-8',capture_output=True,check=True).stdout
 def sql(db, query):
  return docker('psql','-X','-q','-A','-t','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,input=query).strip()
 def testsql(query):
  return sql(DB, "DO $$ BEGIN IF current_database() <> 'vitanex_performance_test' THEN RAISE EXCEPTION 'Wrong database'; END IF; END $$;\n"+query)
 if not a.audit_only and not (a.prepare ^ a.reuse_verified_clone): p.error('Choose --prepare or --reuse-verified-clone')
 if a.prepare and a.audit_only: p.error('--prepare and --audit-only are mutually exclusive')
 if a.prepare:
  if sql('postgres',f"SELECT count(*) FROM pg_database WHERE datname='{DB}';")!='0': raise RuntimeError('Target already exists; refusing to overwrite. Verify or create a fresh clone manually.')
  dump='/tmp/vitanex_perf_'+datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')+'.dump'
  docker('pg_dump','-U','postgres','-Fc','-f',dump,a.source)
  docker('createdb','-U','postgres',DB)
  docker('pg_restore','-U','postgres','--exit-on-error','--single-transaction','-d',DB,dump)
  docker('rm',dump)
 out=Path(a.output) if a.exact_output else Path(a.output)/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'); out.mkdir(parents=True)
 audit=Path(__file__).with_name('01_database_audit.sql').read_text(encoding='utf-8')
 (out/'audit.txt').write_text(sql(a.source,audit),encoding='utf-8')
 source_counts=table_metrics(sql,a.source,out,'source_tables.csv')
 if a.audit_only: print(out); return
 clone_counts=table_metrics(sql,DB,out,'clone_tables.csv')
 if clone_counts!=source_counts: raise RuntimeError('Clone counts differ from source: rebuild a fresh clone')
 if source_counts.get('vital_reading',0)<1000000: raise RuntimeError('Expected at least one million vital readings for the project benchmark')
 testsql('ANALYZE;')
 (out/'clone_audit.txt').write_text(testsql(audit),encoding='utf-8')
 cases=[case for case in CASES if not a.cases or case[0] in a.cases]
 (out/'queries.json').write_text(json.dumps([dict(id=i,table=t,query=q,existing=e,variants=v,**CASE_CONTEXT[i]) for i,t,q,e,v in cases],indent=2),encoding='utf-8')
 (out/'statistics.txt').write_text(testsql(Path(__file__).with_name('02_statistics_verification.sql').read_text(encoding='utf-8')),encoding='utf-8')
 # Verify known schema and indexes before any experiment; fail closed on drift.
 for ident,table,query,existing,variants in cases:
  testsql('BEGIN READ ONLY; '+role_sql(ident)+'EXPLAIN (FORMAT JSON) '+query+'; ROLLBACK;')
  if existing:
   safe=testsql(f"SELECT count(*) FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid WHERE c.oid=to_regclass('public.{existing}') AND i.indrelid='public.{table}'::regclass AND i.indisvalid AND NOT i.indisunique AND NOT i.indisprimary AND NOT i.indisexclusion AND NOT i.indisreplident AND NOT i.indisclustered AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conindid=i.indexrelid);")
   if safe!='1': raise RuntimeError(f'{existing} missing or no longer safe to compare; review integrated schema.')
 rows=[]
 for ident,table,query,existing,variants in cases:
  for variant,definition in [('current',None)]+([('without_selected_index',None)] if existing else [])+variants:
   print(ident,variant,flush=True)
   ddl=''
   if variant!='current' and existing: ddl+=f'DROP INDEX public.{existing};\n'
   if definition: ddl+=f'CREATE INDEX perf_candidate_idx ON public.{table} {definition};\n'
   size_expr="pg_relation_size('public.perf_candidate_idx')" if definition else (f"pg_relation_size('public.{existing}')" if variant=='current' and existing else 'NULL')
   # One session, warm-up then repeated plans; all index changes rolled back.
   explain='EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+query+';\n'
   # Establish the same RLS role and UTC context as the application after index DDL.
   # Constant-memory, order-independent multiset fingerprint. Two independent
   # 64-bit hashes make changed values/IDs detectable without string_agg memory
   # growth on the unbounded worker query.
   fingerprint=(
    "SELECT json_build_object('rows',count(*),"
    "'hash_a',COALESCE(sum(hashtextextended(to_jsonb(q)::text,0)::numeric),0),"
    "'hash_b',COALESCE(sum(hashtextextended(to_jsonb(q)::text,1)::numeric),0)) "
    "FROM ("+query+") q;\n"
   )
   raw=testsql("BEGIN; SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='180s';\n"+ddl+f"SELECT json_build_object('index_bytes',{size_expr});\n"+role_sql(ident)+"EXPLAIN (FORMAT JSON) "+query+";\n"+explain*(a.runs+1)+fingerprint+"ROLLBACK;")
   decoder=json.JSONDecoder(); objects=[]
   while raw.strip():
    raw=raw.lstrip(); obj,end=decoder.raw_decode(raw); objects.append(obj); raw=raw[end:]
   meta=objects[0]; estimated=objects[1]; plans=[x[0] for x in objects[2:-1]]; signature=objects[-1]
   (out/f'{ident}_{variant}_estimate.json').write_text(json.dumps(estimated,indent=2),encoding='utf-8')
   if variant=='current':
    baseline_signature=signature
    if not signature['rows']: print(f'WARNING: {ident} returned zero rows; not sufficient evidence for index selection', flush=True)
   equivalent=signature==baseline_signature
   if len(plans)!=a.runs+1: raise RuntimeError('Unexpected number of plans')
   (out/f'{ident}_{variant}.json').write_text(json.dumps(plans,indent=2),encoding='utf-8')
   measured=plans[1:]; med=lambda f: statistics.median(f(x) for x in measured)
   def nodes(node):
    yield node
    for child in node.get('Plans',[]): yield from nodes(child)
   result_digest=f"{signature['hash_a']}:{signature['hash_b']}"
   rows.append(dict(test=ident,role=CASE_CONTEXT[ident]['role'],source=CASE_CONTEXT[ident]['source'],variant=variant,result_equivalent=equivalent,result_digest=result_digest,runs=a.runs,median_ms=med(lambda x:x['Execution Time']),min_ms=min(x['Execution Time'] for x in measured),max_ms=max(x['Execution Time'] for x in measured),p95_ms=sorted(x['Execution Time'] for x in measured)[__import__('math').ceil(.95*len(measured))-1],median_planning_ms=med(lambda x:x['Planning Time']),median_shared_hit=med(lambda x:x['Plan'].get('Shared Hit Blocks',0)),median_shared_read=med(lambda x:x['Plan'].get('Shared Read Blocks',0)),result_rows=signature['rows'],index_bytes=meta['index_bytes'],scan_types='; '.join(sorted({n['Node Type'] for x in measured for n in nodes(x['Plan']) if 'Scan' in n['Node Type']})),indexes_used='; '.join(sorted({n['Index Name'] for x in measured for n in nodes(x['Plan']) if 'Index Name' in n}))))
   baseline=next(r for r in rows if r['test']==ident and r['variant']=='current')['median_ms']; rows[-1]['improvement_pct_vs_current']=round(100*(baseline-rows[-1]['median_ms'])/baseline,2) if baseline and equivalent else ''
   with (out/'comparison.csv').open('w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
   if not equivalent: raise RuntimeError(f'Result mismatch: {ident}/{variant}; inspect query and plans')
 print('Completed:',out)
if __name__=='__main__':
 try: main()
 except subprocess.CalledProcessError as e: print(e.stderr,file=sys.stderr); sys.exit(1)
