"""Recovery only: distribution and supplemental comparisons on disposable local synthetic databases."""
import argparse,csv,json,os,shutil,subprocess,sys,tempfile,time,uuid,hashlib,statistics,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; P=Path(__file__).resolve().parent
CONTAINER='rutgers_postgresql'
STAGES=('constraint_only','original','optimized')
PHASE7={'idx_notification_patient_delivered','idx_notification_clinician_delivered','idx_alert_rule_plan','idx_followup_patient_open'}
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--confirm-local-synthetic',action='store_true',required=True);p.add_argument('--runs',type=int,default=7,choices=range(3,31));a=p.parse_args()
 from query_catalog import CASES, CASE_CONTEXT
 from run_performance_tests import role_sql
 from run_phase7_final import decode,stats,save
 tag=uuid.uuid4().hex[:10];prefix='vitanex_recovery_'+tag; remote='/tmp/'+prefix;out=ROOT/'performance_results'/prefix;out.mkdir(parents=True); print(out,flush=True)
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
 try:
  if not any(x.endswith(':5401') for x in docker('port',CONTAINER,'5432/tcp').splitlines()):raise RuntimeError('Expected local port 5401')
  # Setup scripts contain cluster role creation/grants. Require existing roles and memberships, so those statements are no-ops.
  if sql('postgres',"SELECT count(*) FROM pg_roles WHERE rolname IN ('vitanex_patient','vitanex_clinician','vitanex_auth','vitanex_service','vitanex_api','vitanex_simulation')")!='6':raise RuntimeError('Expected existing VitaNex roles; refusing cluster role creation')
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
    for stage in ('optimized',):
     db=prefix+f'_{n}_{stage}'; label=f'{n}_{stage}'
     def experiment():
      create(db,template);t=time.perf_counter();remove=[x for x in optional if stage=='constraint_only' or (stage=='original' and x['name'] in PHASE7)]
      if remove:sql(db,';'.join('DROP INDEX '+ident(x['schema'])+'.'+ident(x['name']) for x in remove)+';')
      config=time.perf_counter()-t
      with (generated/'clinician.csv').open() as f:specialty='on' if 'specialty' in next(csv.reader(f)) else 'off'
      core=runfile(db,'data/loaders/load_demo_data.sql','-v','clinician_has_specialty='+specialty);clinical=runfile(db,'clinical.sql');t=time.perf_counter();sql(db,'ANALYZE');analyze=time.perf_counter()-t
      count=int(sql(db,'SELECT count(*) FROM patient'));readings=int(sql(db,'SELECT count(*) FROM vital_reading'));assert count==n and (n!=3000 or readings>=1000000)
      expected={750:296749,1500:595067,3000:1175055}
      if readings!=expected[n]:raise RuntimeError(f'Fixture mismatch: {readings} vs {expected[n]}')
      record(label+'_audit',lambda:audit(db,label))
      record(label+'_distribution',lambda:distribution(db,label))
      if n==3000 and stage=='optimized':
       # Run existing test helpers in temporary copies with unique DB guard, never the fixed legacy DB.
       helpers=w/'helpers';helpers.mkdir();
       for name in ('run_performance_tests.py','query_catalog.py','benchmark_extra.py','notification_sensitivity.py','run_adherence_query_comparison.py'):shutil.copy2(P/name,helpers/name)
       clone=prefix+'_extra';create(clone,db)
       for f in helpers.glob('*.py'):
        if f.name in ('run_performance_tests.py','benchmark_extra.py','run_adherence_query_comparison.py'):
         f.write_text(f.read_text().replace('vitanex_performance_test',clone),encoding='utf-8')
       # The legacy notification helper expects 12,600 rows; this final fixture has 5,252.
       # Keep actual fixture rows, validate exact NTILE bucket allocation instead.
       notice=helpers/'notification_sensitivity.py'
       text=notice.read_text()
       old="if total != 12600 or any(m['distribution'].get(k,0)*100 != total*v for k,v in zip(('PENDING','SENT','READ','CANCELLED'),dist)):"
       new="if total != fixture_total or any(m['distribution'].get(k,0) != expected[k] for k in expected):"
       if old not in text:raise RuntimeError('Unexpected notification helper version')
       text=text.replace(old,new).replace("                    total=sum(m['distribution'].values())","""                    total=sum(m['distribution'].values())
                    fixture_total=int(sql(a.container,'SELECT count(*) FROM public.notification;'))
                    base, extra=divmod(fixture_total,100)
                    expected={}; start=0
                    for status,pct in zip(('PENDING','SENT','READ','CANCELLED'),dist):
                        expected[status]=base*pct+max(0,min(start+pct,extra)-start)
                        start+=pct""")
       compile(text,str(notice),'exec');notice.write_text(text,encoding='utf-8')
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
  write('coverage.json',{'recovery_only':True,'expected_groups':['750_optimized_distribution','1500_optimized_distribution','3000_optimized_distribution','notification_read','notification_write','vital_write','adherence'],'completed_groups':[k for k,v in manifest.items() if v['status']=='completed'],'prior_results_untouched':True})
 if any(x['status']=='failed' for x in manifest.values()) or any(manifest.get(k,{}).get('status')!='completed' for k in ('750_optimized_distribution','1500_optimized_distribution','3000_optimized_distribution','notification_read','notification_write','vital_write','adherence')):sys.exit(1)
if __name__=='__main__':main()
