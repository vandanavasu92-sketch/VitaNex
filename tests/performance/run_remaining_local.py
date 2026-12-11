"""Sequential local-only performance runner. No policy or trigger alterations."""
import argparse,csv,json,os,shutil,subprocess,sys,tempfile,time,uuid,hashlib,statistics,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; P=Path(__file__).resolve().parent
CONTAINER='rutgers_postgresql'
STAGES=('constraint_only','original','optimized')
PHASE7={'idx_notification_patient_delivered','idx_notification_clinician_delivered','idx_alert_rule_plan','idx_followup_patient_open'}
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--confirm-local-synthetic',action='store_true',required=True);p.add_argument('--runs',type=int,default=7,choices=range(3,31));p.add_argument('--previous',type=Path,help='Completed final loading benchmark output directory');a=p.parse_args()
 from remaining_query_catalog import CASES, CASE_CONTEXT
 from run_performance_tests import role_sql
 from run_phase7_final import decode,stats,save
 tag=uuid.uuid4().hex[:10];prefix='vitanex_rem_'+tag; remote='/tmp/'+prefix;out=ROOT/'performance_results'/prefix;out.mkdir(parents=True); print(out,flush=True)
 manifest={}; owned=[]; measurements=[]; loads=[]
 def write(name,obj): (out/name).write_text(json.dumps(obj,indent=2),encoding='utf-8')
 def record(key,fn):
  t=time.perf_counter();print(key,flush=True)
  try:fn();manifest[key]={'status':'completed','seconds':time.perf_counter()-t}
  except Exception as e:manifest[key]={'status':'failed','error':str(e),'seconds':time.perf_counter()-t};print(str(e),flush=True)
  finally:write('manifest.json',manifest)
 def docker(*args,**kw):
  r=subprocess.run(['docker',*args],capture_output=True,text=True,encoding='utf-8',**kw)
  if r.returncode:raise RuntimeError(r.stderr or r.stdout)
  return r.stdout.strip()
 def sql(db,q):
  if db not in owned and db!='postgres':raise RuntimeError('Unowned database')
  return docker('exec','-i',CONTAINER,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,input=q)
 def create(db,template=None):
  assert db.startswith(prefix)
  docker('exec',CONTAINER,'createdb','-U','postgres',*(['-T',template] if template else []),db);owned.append(db)
 def drop(db):
  if db not in owned:raise RuntimeError('Unowned database')
  docker('exec',CONTAINER,'dropdb','-U','postgres',db);owned.remove(db)
 def runfile(db,path,*opts):
  t=time.perf_counter(); log=out/(db+'_'+Path(path).stem+'.log')
  with log.open('w',encoding='utf-8') as f:subprocess.run(['docker','exec','-w',remote,CONTAINER,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,*opts,'-f',path],stdout=f,stderr=subprocess.STDOUT,check=True)
  return time.perf_counter()-t
 def ident(s):return '"'+s.replace('"','""')+'"'
 def audit(db,label):
  q="SELECT format('SELECT json_build_object(''table'',%L,''rows'',count(*),''table_bytes'',pg_table_size(%L::regclass),''index_bytes'',pg_indexes_size(%L::regclass)) FROM %I.%I;',schemaname||'.'||relname,schemaname||'.'||relname,schemaname||'.'||relname,schemaname,relname) FROM pg_stat_user_tables WHERE schemaname IN ('public','simulation') ORDER BY schemaname,relname\n\\gexec\n"
  tables=[json.loads(x) for x in sql(db,q).splitlines()];save(out/(label+'_tables.csv'),tables)
  indexes=json.loads(sql(db,"SELECT coalesce(json_agg(x),'[]') FROM (SELECT schemaname,tablename,indexname,indexdef,pg_relation_size(format('%I.%I',schemaname,indexname)::regclass) bytes FROM pg_indexes WHERE schemaname IN ('public','simulation')) x"));save(out/(label+'_indexes.csv'),indexes)
  write(label+'_storage.json',dict(database_bytes=int(sql(db,'SELECT pg_database_size(current_database())')),index_count=len(indexes),total_rows=sum(x['rows'] for x in tables)))
 def distribution(db,label):
  groups={'readings_patient':'SELECT patient_id,count(*) n FROM vital_reading GROUP BY patient_id','patients_clinician':'SELECT clinician_id,count(*) n FROM patient GROUP BY clinician_id','readings_type':'SELECT vital_type_id,count(*) n FROM vital_reading GROUP BY vital_type_id','readings_source':'SELECT source,count(*) n FROM vital_reading GROUP BY source','readings_hour':"SELECT date_trunc('hour', recorded_at) AS reading_hour,count(*) n FROM vital_reading GROUP BY 1",'notifications':'SELECT status,(recipient_patient_id IS NOT NULL) patient_recipient,count(*) n FROM notification GROUP BY 1,2','alerts':'SELECT severity,status,count(*) n FROM alert GROUP BY 1,2'}
  for k,q in groups.items():write(label+'_'+k+'.json',json.loads(sql(db,"SELECT coalesce(json_agg(x),'[]') FROM ("+q+") x")))
 # Reuse only explicit previous directory, and only matching query text and complete plans.
 previous={};prior_load={}
 if a.previous:
  prev=a.previous.resolve(); validation=json.loads((prev/'validation.json').read_text());
  if not validation.get('completed'):raise RuntimeError('Previous benchmark is not complete')
  hashes={x['id']:x['sha256'] for x in json.loads((prev/'queries.json').read_text())}
  for r in csv.DictReader((prev/'measurements.csv').open()):
   n=int(r['patients']);stage=r['stage'];case=r['test'];q=next((c[2] for c in CASES if c[0]==case),None);f=prev/f'{n}_{stage}_{case}.json'
   if q and hashes.get(case)==hashlib.sha256(q.encode()).hexdigest() and r['equivalent'].lower()=='true' and f.exists() and len(json.loads(f.read_text()))==a.runs:previous[n,stage,case]=(r,f)
  for r in csv.DictReader((prev/'loading.csv').open()):
   if int(r['patients'])==3000 and int(r['readings'])>=1000000 and float(r['total_loader_wall_seconds'])>0:prior_load[3000,r['stage']]=r
  previous={k:v for k,v in previous.items() if all((k[0],st,k[2]) in previous for st in STAGES)}
  write('previous_reference.json',{'directory':str(prev),'query_cases':len(previous),'loading_cases':len(prior_load),'limitation':'Prior environment and final backend SQL equivalence still require review.'})
 try:
  if not any(x.endswith(':5401') for x in docker('port',CONTAINER,'5432/tcp').splitlines()):raise RuntimeError('Expected local port 5401')
  # Setup scripts contain cluster role creation/grants. Require existing roles and memberships, so those statements are no-ops.
  if sql('postgres',"SELECT count(*) FROM pg_roles WHERE rolname IN ('vitanex_patient','vitanex_clinician','vitanex_auth','vitanex_service','vitanex_api','vitanex_worker')")!='6':raise RuntimeError('Expected existing VitaNex roles; refusing cluster role creation')
  if sql('postgres',"SELECT (pg_has_role('vitanex_api','vitanex_patient','MEMBER') AND pg_has_role('vitanex_api','vitanex_clinician','MEMBER') AND pg_has_role('vitanex_api','vitanex_auth','MEMBER'))::int")!='1':raise RuntimeError('Expected existing API memberships')
  write('environment.json',{'container':CONTAINER,'postgres':sql('postgres','SHOW server_version'),'seed':42,'runs':a.runs,'git':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'queries':[{'id':c[0],'sql':c[2],'context':CASE_CONTEXT.get(c[0],{})} for c in CASES]})
  with tempfile.TemporaryDirectory() as tmp:
   w=Path(tmp);
   for folder in ('database','data/generators','data/loaders','common'):shutil.copytree(ROOT/folder,w/folder)
   t=time.perf_counter()
   with (out/'generation.log').open('w') as f:
    for cmd in ([sys.executable,'-m','data.generators.core_data'],[sys.executable,'-c','from data.generators.generate_dataset import generate_dataset; print(generate_dataset())']):subprocess.run(cmd,cwd=w,stdout=f,stderr=subprocess.STDOUT,check=True)
   write('generation.json',{'seconds':time.perf_counter()-t,'patients':3000})
   api_role=w/'database/security/03_api_role.sql'
   api_role.write_text(re.sub(r'^GRANT vitanex_(patient|clinician|auth) TO vitanex_api;\s*$', '', api_role.read_text(), flags=re.M),encoding='utf-8')
   generated=w/'data/generated'; full=w/'full_csv';generated.rename(full)
   original_clinical=(w/'data/generators/clinical_demo_data.sql').read_text()
   docker('exec',CONTAINER,'mkdir','-p',remote);docker('cp',str(w/'database'),CONTAINER+':'+remote+'/database');docker('exec',CONTAINER,'mkdir','-p',remote+'/data');docker('cp',str(w/'data/loaders'),CONTAINER+':'+remote+'/data/loaders')
   template=prefix+'_schema';create(template);schema_seconds=runfile(template,'database/setup_database.sql')
   inventory=json.loads(sql(template,"SELECT coalesce(json_agg(json_build_object('schema',n.nspname,'name',c.relname,'ddl',pg_get_indexdef(c.oid),'optional',NOT i.indisunique AND NOT i.indisexclusion AND NOT EXISTS(SELECT 1 FROM pg_constraint k WHERE k.conindid=c.oid))), '[]') FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('public','simulation')"));write('index_inventory.json',inventory);optional=[x for x in inventory if x['optional']];assert PHASE7 <= {x['name'] for x in optional}
   for n in (750,1500,3000):
    def prepare():
     if generated.exists():shutil.rmtree(generated)
     generated.mkdir(); ids={};counts={};t=time.perf_counter()
     # Nested first-N patient cohorts; retain all clinicians and their accounts.
     rules=[('clinician',None,None),('patient','patient_id',None),('user_account','patient_id',None),('device','patient_id','device_id'),('device_status_history','device_id',None),('monitoring_plan','patient_id','plan_id'),('monitoring_schedule','plan_id','schedule_id'),('vital_reading','patient_id','reading_id'),('blood_pressure_detail','reading_id',None),('step_aggregate','reading_id',None),('sleep_session','reading_id',None),('reading_context','reading_id',None),('scheduled_reading_occurrence','schedule_id',None)]
     for table,key,collect in rules:
      count=0
      with (full/(table+'.csv')).open(encoding='utf-8-sig',newline='') as src,(generated/(table+'.csv')).open('w',encoding='utf-8',newline='') as dst:
       rd=csv.DictReader(src);wr=csv.DictWriter(dst,fieldnames=rd.fieldnames);wr.writeheader()
       for row in rd:
        v=row.get(key,''); keep=key is None or (key=='patient_id' and ((table=='user_account' and not v) or (v and int(v)<=n))) or (key in ids and v in ids[key])
        if keep:
         wr.writerow(row);count+=1
         if collect:ids.setdefault(collect,set()).add(row[collect])
      counts[table]=count
     write(f'{n}_csv_counts.json',{'seconds':time.perf_counter()-t,'counts':counts})
     # Scale only test-copy clinical fixture caps; leave all database integrity code untouched.
     clinical=original_clinical.replace('7200',str(n*12//5)).replace('3000',str(n)).replace('LIMIT 4200',f'LIMIT {n*7//5}')
     (w/'clinical.sql').write_text(clinical,encoding='utf-8')
     docker('exec',CONTAINER,'rm','-rf',remote+'/data/generated');docker('cp',str(generated),CONTAINER+':'+remote+'/data/generated');docker('cp',str(w/'clinical.sql'),CONTAINER+':'+remote+'/clinical.sql')
    record(f'{n}_prepare',prepare)
    if manifest[f'{n}_prepare']['status']!='completed':continue
    sigs={}
    for stage in STAGES:
     db=prefix+f'_{n}_{stage}'; label=f'{n}_{stage}'
     def experiment():
      # Always build optimized full fixture for supplemental tests; skip prior query executions individually.
      if (n,stage) in prior_load and all((n,stage,c[0]) in previous for c in CASES) and stage!='optimized':
       loads.append(dict(prior_load[n,stage],provenance='previous'));save(out/'loading.csv',loads)
       for filename in (f'tables_{n}_{stage}.csv','storage.csv','index_inventory.csv'):
        if (prev/filename).exists():shutil.copy2(prev/filename,out/('previous_'+filename))
       for c in CASES:measurements.append(dict(previous[n,stage,c[0]][0],provenance='previous'));shutil.copy2(previous[n,stage,c[0]][1],out/f'{label}_{c[0]}.json')
       save(out/'measurements.csv',measurements);return
      create(db,template);t=time.perf_counter();remove=[x for x in optional if stage=='constraint_only' or (stage=='original' and x['name'] in PHASE7)]
      if remove:sql(db,';'.join('DROP INDEX '+ident(x['schema'])+'.'+ident(x['name']) for x in remove)+';')
      config=time.perf_counter()-t
      with (generated/'clinician.csv').open() as f:specialty='on' if 'specialty' in next(csv.reader(f)) else 'off'
      core=runfile(db,'data/loaders/load_demo_data.sql','-v','clinician_has_specialty='+specialty);clinical=runfile(db,'clinical.sql');t=time.perf_counter();sql(db,'ANALYZE');analyze=time.perf_counter()-t
      count=int(sql(db,'SELECT count(*) FROM patient'));readings=int(sql(db,'SELECT count(*) FROM vital_reading'));assert count==n and (n!=3000 or readings>=1000000)
      loads.append(dict(patients=n,stage=stage,schema_template_seconds=schema_seconds,index_configuration_seconds=config,core_loader_wall_seconds=core,clinical_loader_wall_seconds=clinical,total_loader_wall_seconds=core+clinical,analyze_seconds=analyze,readings=readings));save(out/'loading.csv',loads)
      audit(db,label)
      if stage=='optimized':distribution(db,label)
      for case,table,q,*_ in CASES:
       # Reused query evidence belongs to the prior cohort, not the independent load cohort.
       if (n,stage,case) in previous:
        r,f=previous[n,stage,case];measurements.append(dict(r,provenance='previous',mean_ms=statistics.mean(x['Execution Time'] for x in json.loads(f.read_text()))));shutil.copy2(f,out/f'{label}_{case}.json');continue
       q=q.strip().rstrip(';');raw=sql(db,"BEGIN READ ONLY; SET LOCAL statement_timeout='300s'; "+role_sql(case)+('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q+';\n')*(a.runs+1)+"SELECT json_build_object('rows',count(*),'hash',coalesce(sum(hashtextextended(to_jsonb(q)::text,0)::numeric),0)) FROM ("+q+") q; ROLLBACK;")
       data=decode(raw);plans=[x[0] for x in data[1:-1]];sig=data[-1];assert len(plans)==a.runs
       if stage=='constraint_only':sigs[case]=sig
       vals=[x['Execution Time'] for x in plans];measurements.append(dict(patients=n,stage=stage,test=case,result_rows=sig['rows'],equivalent=(sig==sigs[case] if case in sigs else 'not_verified'),mean_ms=statistics.mean(vals),**stats(vals)));write(f'{label}_{case}.json',plans);save(out/'measurements.csv',measurements)
      if n==3000 and stage=='optimized':
       # Run existing test helpers in temporary copies with unique DB guard, never the fixed legacy DB.
       helpers=w/'helpers';shutil.copytree(P,helpers,ignore=shutil.ignore_patterns('__pycache__'))
       clone=prefix+'_extra';create(clone,db)
       for f in helpers.glob('*.py'):
        if f.name in ('run_performance_tests.py','benchmark_extra.py','run_adherence_query_comparison.py'):
         f.write_text(f.read_text().replace('vitanex_performance_test',clone),encoding='utf-8')
       common=['--confirm-local-synthetic','--container',CONTAINER,'--runs',str(a.runs),'--output',str(out)]
       def child(script,*args):
        with (out/(script+'_'+str(uuid.uuid4())[:8]+'.log')).open('w') as f:subprocess.run([sys.executable,str(helpers/script),*args],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True)
       for mode in ('read','write'):record('notification_'+mode,lambda mode=mode:child('notification_sensitivity.py',*common,'--mode',mode))
       record('vital_write',lambda:child('benchmark_extra.py','write',*common))
       record('adherence',lambda:child('run_adherence_query_comparison.py',*common,'--reuse-verified-clone','--source',db));drop(clone)
      drop(db)
     record(label,experiment)
   manifest['rls_policy_before_after']={'status':'not_run','reason':'Policy changes prohibited; existing-policy queries measured, historical comparison requires review.'}
   manifest['catalog_source_review']={'status':'manual_review_required','reason':'Existing final_query_catalog snapshots are executed; exact correspondence to every final backend query is not automatically established.'}
 finally:
  for db in reversed(owned[:]):
   try:drop(db)
   except Exception as e:manifest['cleanup_'+db]={'status':'failed','error':str(e)}
  try:docker('exec',CONTAINER,'rm','-rf',remote)
  except Exception as e:manifest['cleanup_files']={'status':'failed','error':str(e)}
  write('manifest.json',manifest)
  write('coverage.json',{'loading_configurations':len({(int(r['patients']),r['stage']) for r in loads}),'query_configurations':len({(int(r['patients']),r['stage'],r['test']) for r in measurements}),'expected_loading':9,'expected_query_configurations':207,'query_catalog_review_pending':True,'rls_policy_comparison_excluded':True})
 if any(x['status']=='failed' for x in manifest.values()):sys.exit(1)
if __name__=='__main__':main()
