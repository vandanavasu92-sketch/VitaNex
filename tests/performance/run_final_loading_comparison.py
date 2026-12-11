"""Fresh synthetic, isolated Docker benchmark; independent full-scale loads and same-data query scale tests."""
import argparse, csv, json, os, shutil, subprocess, sys, tempfile, time, uuid, secrets, re, hashlib
from pathlib import Path
from run_phase7_final import ROOT, DELETE, decode, stats, save
from final_query_catalog import CASES
from run_performance_tests import role_sql

def main():
 p=argparse.ArgumentParser(); p.add_argument('--confirm-local-synthetic',action='store_true',required=True); p.add_argument('--load-only',action='store_true'); p.add_argument('--runs',type=int,default=7); p.add_argument('--scales',nargs='+',type=int,choices=[750,1500,3000],default=[750,1500,3000]); p.add_argument('--cases',nargs='+',choices=[c[0] for c in CASES]); a=p.parse_args()
 if a.runs<1: p.error('runs must be positive')
 tag=uuid.uuid4().hex[:10]; name='vitanex_final_loading_'+tag; out=ROOT/'performance_results'/name; out.mkdir(parents=True); print('Results:',out,flush=True)
 def host(*args,**kw): return subprocess.run(['docker',*args],check=True,**kw)
 def sql(db,q): return host('exec','-i',name,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,input=q,text=True,encoding='utf-8',capture_output=True).stdout.strip()
 def runfile(db,file,*options):
  t=time.perf_counter(); log=out/(db+'_'+Path(file).stem+'.log')
  with log.open('w',encoding='utf-8') as f: host('exec','-w','/phase7',name,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,*options,'-f',file,stdout=f,stderr=subprocess.STDOUT)
  return time.perf_counter()-t
 (out/'queries.json').write_text(json.dumps([dict(id=c[0],table=c[1],sql=c[2],sha256=hashlib.sha256(c[2].encode()).hexdigest()) for c in CASES],indent=2))
 rows=[]; sizes=[]; prep=[]; started=False; complete=False
 try:
  with tempfile.TemporaryDirectory() as tmp:
   work=Path(tmp)
   for folder in ('database','data/generators','data/loaders','common'): shutil.copytree(ROOT/folder,work/folder)
   t=time.perf_counter()
   with (out/'generation.log').open('w') as f:
    for cmd in ([sys.executable,'-m','data.generators.core_data'],[sys.executable,'-c','from data.generators.generate_dataset import generate_dataset; print(generate_dataset())']): subprocess.run(cmd,cwd=work,stdout=f,stderr=subprocess.STDOUT,check=True)
   generation=time.perf_counter()-t
   image=host('inspect','--format','{{.Image}}','rutgers_postgresql',capture_output=True,text=True).stdout.strip()
   host('run','-d','--name',name,'-e','POSTGRES_PASSWORD='+secrets.token_hex(24),image,capture_output=True); started=True
   for _ in range(90):
    if subprocess.run(['docker','exec',name,'pg_isready','-U','postgres'],capture_output=True).returncode==0: break
    time.sleep(1)
   else: raise RuntimeError('Database not ready')
   host('exec',name,'mkdir','-p','/phase7'); host('cp',str(work)+os.sep+'.',name+':/phase7'); host('exec',name,'createdb','-U','postgres','fresh')
   schema=runfile('fresh','database/setup_database.sql')
   with (work/'data/generated/clinician.csv').open(encoding='utf-8-sig') as f: specialty='on' if 'specialty' in next(csv.reader(f)) else 'off'
   inventory=json.loads(sql('fresh',"SELECT coalesce(json_agg(json_build_object('schema',n.nspname,'name',c.relname,'ddl',pg_get_indexdef(c.oid),'optional',NOT i.indisunique AND NOT i.indisexclusion AND NOT EXISTS(SELECT 1 FROM pg_constraint k WHERE k.conindid=c.oid))), '[]') FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('public','simulation');")); save(out/'index_inventory.csv',inventory)
   phase7={'idx_notification_patient_delivered','idx_notification_clinician_delivered','idx_alert_rule_plan','idx_followup_patient_open'}
   optional=[x for x in inventory if x['optional']]
   if not phase7 <= {x['name'] for x in optional}: raise RuntimeError('Expected indexes missing')
   def ident(s): return '"'+s.replace('"','""')+'"'
   full_counts={}
   for stage in ('constraint_only','original','optimized'):
    db='fresh' if stage=='optimized' else 'load_'+stage
    if db!='fresh': host('exec',name,'createdb','-U','postgres','-T','fresh',db)
    t=time.perf_counter()
    remove=[x for x in optional if stage=='constraint_only' or (stage=='original' and x['name'] in phase7)]
    if remove: sql(db,';\n'.join('DROP INDEX '+ident(x['schema'])+'.'+ident(x['name']) for x in remove)+';')
    config_seconds=time.perf_counter()-t
    print('Loading 3000 patients:',stage,flush=True)
    core=runfile(db,'data/loaders/load_demo_data.sql','-v','clinician_has_specialty='+specialty)
    clinical=runfile(db,'data/generators/clinical_demo_data.sql')
    t=time.perf_counter(); sql(db,'ANALYZE;'); analyze=time.perf_counter()-t
    counts=json.loads(sql(db,"SELECT json_build_object('patients',(SELECT count(*) FROM patient),'readings',(SELECT count(*) FROM vital_reading),'occurrences',(SELECT count(*) FROM scheduled_reading_occurrence),'alerts',(SELECT count(*) FROM alert),'notifications',(SELECT count(*) FROM notification))"))
    full_counts[stage]=counts
    if counts['patients']!=3000 or counts['readings']<1000000: raise RuntimeError('Unexpected full load counts')
    prep.append(dict(stage=stage,patients=3000,generation_seconds=generation,schema_template_seconds=schema,index_configuration_seconds=config_seconds,core_loader_wall_seconds=core,clinical_loader_wall_seconds=clinical,total_loader_wall_seconds=core+clinical,additional_analyze_seconds=analyze,index_count=int(sql(db,"SELECT count(*) FROM pg_indexes WHERE schemaname IN ('public','simulation')")),database_bytes=int(sql(db,'SELECT pg_database_size(current_database())')),**{k:v for k,v in counts.items() if k!='patients'}))
    for label, stem in [('core','load_demo_data'),('clinical','clinical_demo_data')]:
     raw=(out/(db+'_'+stem+'.log')).read_text(encoding='utf-8')
     m=re.search(r'(?:clinical_)?load_seconds\s*\n[ -]+\n\s*([0-9.]+)',raw)
     prep[-1][label+'_sql_load_seconds']=float(m[1]) if m else ''
    save(out/'loading.csv',prep)
    if db!='fresh': host('exec',name,'dropdb','-U','postgres',db)
   (out/'load_counts.json').write_text(json.dumps(full_counts,indent=2))
   if a.load_only:
    complete=True
    return
   for n in sorted(set(a.scales)):
    db='scale_'+str(n); host('exec',name,'createdb','-U','postgres','-T','fresh',db)
    if n<3000:
     keep=f'CREATE TEMP TABLE keep_patient AS SELECT patient_id FROM patient ORDER BY CASE WHEN patient_id IN (1,4) THEN 0 ELSE 1 END,row_number() OVER (PARTITION BY clinician_id ORDER BY patient_id),patient_id LIMIT {n};'
     deletes='\n'.join(f'DELETE FROM public.{t} WHERE '+(f'{pred} NOT IN (SELECT patient_id FROM keep_patient)' if pred=='patient_id' else pred)+';' for t,pred in DELETE)
     sql(db,'BEGIN; SET LOCAL statement_timeout=\'900s\'; SET CONSTRAINTS ALL DEFERRED; '+keep+deletes+'COMMIT;'); sql(db,'VACUUM FULL ANALYZE;')
    assert int(sql(db,'SELECT count(*) FROM patient'))==n
    sigs={}
    for stage in ('constraint_only','original','optimized'):
     t=time.perf_counter()
     if stage=='constraint_only': sql(db,';\n'.join('DROP INDEX '+ident(x['schema'])+'.'+ident(x['name']) for x in optional)+';')
     else: sql(db,';\n'.join(x['ddl'] for x in optional if (x['name'] in phase7)==(stage=='optimized'))+';')
     index_seconds=time.perf_counter()-t; t=time.perf_counter(); sql(db,'ANALYZE;'); analyze_seconds=time.perf_counter()-t
     audit=sql(db,"SELECT format('SELECT json_build_object(''table'',%L,''rows'',count(*),''table_bytes'',pg_table_size(%L::regclass),''index_bytes'',pg_indexes_size(%L::regclass)) FROM %I.%I;',schemaname||'.'||relname,schemaname||'.'||relname,schemaname||'.'||relname,schemaname,relname) FROM pg_stat_user_tables WHERE schemaname IN ('public','simulation') ORDER BY schemaname,relname\n\\gexec\n")
     tables=[json.loads(x) for x in audit.splitlines()]; save(out/f'tables_{n}_{stage}.csv',tables)
     sizes.append(dict(patients=n,stage=stage,index_seconds=index_seconds,analyze_seconds=analyze_seconds,index_count=int(sql(db,"SELECT count(*) FROM pg_indexes WHERE schemaname IN ('public','simulation')")),database_bytes=int(sql(db,'SELECT pg_database_size(current_database())')),total_rows=sum(x['rows'] for x in tables))); save(out/'storage.csv',sizes)
     for case,table,q,*_ in CASES:
      if a.cases and case not in a.cases: continue
      print(n,stage,case,flush=True); q=q.strip().rstrip(';')
      raw=sql(db,"BEGIN READ ONLY; SET LOCAL statement_timeout='300s'; "+role_sql(case)+('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q+';\n')*(a.runs+1)+"SELECT json_build_object('rows',count(*),'hash',coalesce(sum(hashtextextended(to_jsonb(q)::text,0)::numeric),0)) FROM ("+q+") q; ROLLBACK;")
      data=decode(raw); plans=[x[0] for x in data[1:-1]]; signature=data[-1]; assert len(plans)==a.runs
      if stage=='constraint_only': sigs[case]=signature
      rows.append(dict(patients=n,stage=stage,test=case,result_rows=signature['rows'],equivalent=signature==sigs[case],**stats([x['Execution Time'] for x in plans]))); save(out/'measurements.csv',rows); (out/f'{n}_{stage}_{case}.json').write_text(json.dumps(plans))
    host('exec',name,'dropdb','-U','postgres',db)
   complete=True
 finally:
  (out/'validation.json').write_text(json.dumps(dict(completed=complete,measured_executions=len(rows)*a.runs,all_results_equivalent=(all(r['equivalent'] for r in rows) if rows else None),catalog='historical with selected updated SQL; remaining source review pending',scale_method='fresh full generation then subsets', loading_method='three independent full-scale loads; smaller scales are subsets, not independent loads'),indent=2))
  if started: host('rm','-f','-v',name,capture_output=True)
if __name__=='__main__': main()
