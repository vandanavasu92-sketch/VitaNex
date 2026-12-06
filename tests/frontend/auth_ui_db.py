"""Private database assertions, invoked by Playwright. No hashes returned."""
import os, sys, json, re
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from pwdlib import PasswordHash
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[2]/'.env')
name=os.environ['DB_NAME']
if not re.fullmatch(r'vitanex_ui_test_[0-9a-f]{12}',name) or name!=os.environ.get('VITANEX_UI_DB') or os.environ['DB_HOST'] not in ('localhost','127.0.0.1','::1'):
    raise SystemExit('Refusing non-test database')
req=json.load(sys.stdin); action=req['action']; hasher=PasswordHash.recommended()
with psycopg.connect(host=os.environ['DB_HOST'],port=os.environ['DB_PORT'],dbname=name,user=os.getenv('DB_ADMIN_USER','postgres'),password=os.environ['VITANEX_UI_ADMIN_PASSWORD'],row_factory=dict_row) as conn:
    if action=='expected_clinician':
        result=conn.execute("""SELECT c.clinician_id FROM public.clinician c LEFT JOIN public.patient p ON p.clinician_id=c.clinician_id WHERE c.account_status='ACTIVE' GROUP BY c.clinician_id ORDER BY count(p.patient_id),c.clinician_id LIMIT 1""").fetchone()
    elif action=='clinician':
        result=conn.execute("""SELECT c.clinician_id AS account_id,c.first_name,c.last_name,c.email FROM public.clinician c JOIN public.user_account u ON u.clinician_id=c.clinician_id WHERE c.account_status='ACTIVE' AND u.account_status='ACTIVE' AND u.role='CLINICIAN' ORDER BY c.clinician_id LIMIT 1""").fetchone()
        if not result: raise RuntimeError('No active clinician in clone')
        conn.execute('UPDATE public.user_account SET password_hash=%s WHERE email=%s',(hasher.hash(req['password']),result['email']))
    elif action=='account':
        result=conn.execute("""SELECT u.user_id,u.role,u.account_status,u.patient_id,u.clinician_id,u.password_hash,p.first_name,p.last_name,p.date_of_birth,p.phone,p.clinician_id AS assigned_clinician_id,p.email AS patient_email FROM public.user_account u LEFT JOIN public.patient p ON u.patient_id=p.patient_id WHERE u.email=%s""",(req['email'],)).fetchone()
        if result:
            h=result.pop('password_hash'); result['argon2']=h.startswith('$argon2'); result['password_matches']=hasher.verify(req['password'],h) if req.get('password') else None
            # fingerprint used only to compare failed resets, never expose raw hash
            import hashlib
            result['hash_fingerprint']=hashlib.sha256(h.encode()).hexdigest()
    elif action=='seed_notifications':
        patient=int(req['patient_id']); tag=req['tag']; result=[]
        for i,state in enumerate(['SENT']*21+['READ','PENDING','CANCELLED']):
            row=conn.execute("""INSERT INTO notification(patient_id,recipient_patient_id,notification_type,priority,title,message,status,created_at,sent_at,read_at)
            VALUES (%s,%s,'DEVICE_SYNC_OK','NORMAL',%s,'Synthetic UI fixture',%s,now()-interval '3 minutes',CASE WHEN %s IN ('SENT','READ') THEN now()-interval '2 minutes' END,CASE WHEN %s='READ' THEN now()-interval '1 minute' END) RETURNING notification_id""",(patient,patient,f'{tag}-{i}',state,state,state)).fetchone()
            result.append(dict(row,status=state,title=f'{tag}-{i}'))
    elif action=='seed_dashboard':
        patient=int(req['patient_id'])
        clinician=conn.execute('SELECT clinician_id FROM patient WHERE patient_id=%s',(patient,)).fetchone()['clinician_id']
        for vital,val in enumerate([None,72,98,105,36.7,70,16],1):
            for hours,delta in [(900,0),(480,1),(96,2),(12,3),(1,4)]:
                row=conn.execute("""INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status)
                    VALUES (%s,%s,%s,date_trunc('minute',now())-%s*interval '1 hour',now(),'MANUAL','VALID') RETURNING reading_id""",(patient,vital,None if val is None else val+delta/10,hours)).fetchone()
                if vital==1: conn.execute('INSERT INTO blood_pressure_detail(reading_id,systolic,diastolic) VALUES (%s,%s,%s)',(row['reading_id'],120+delta,78+delta))
        plan=conn.execute("INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date,end_date) VALUES (%s,%s,'UI fixture plan',CURRENT_DATE-1,CURRENT_DATE+7) RETURNING plan_id",(patient,clinician)).fetchone()
        schedule=conn.execute("INSERT INTO monitoring_schedule(plan_id,vital_type_id,frequency_type,scheduled_time,expected_source) VALUES (%s,3,'DAILY','08:00','MANUAL') RETURNING schedule_id",(plan['plan_id'],)).fetchone()
        conn.execute("INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at) VALUES (%s,CURRENT_DATE+interval '1 day 8 hours',CURRENT_DATE+interval '1 day 8 hours 30 minutes')",(schedule['schedule_id'],))
        for due in [2,4]: conn.execute("INSERT INTO follow_up(patient_id,clinician_id,followup_type,description,assigned_at,due_at) VALUES (%s,%s,'REMEASURE',%s,now()-interval '1 day',now()+%s*interval '1 day')",(patient,clinician,'UI follow-up '+str(due),due))
        result=True
    elif action=='snapshot':
        patient=int(req['patient_id'])
        def rows(query): return conn.execute(query,(patient,)).fetchall()
        result={
            'profile':rows("SELECT p.*,c.first_name AS clinician_first_name,c.last_name AS clinician_last_name,c.specialty AS clinician_specialty FROM patient p JOIN clinician c USING(clinician_id) WHERE patient_id=%s")[0],
            'vitals':rows("SELECT r.reading_id,r.vital_type_id,r.numeric_value,r.recorded_at,r.source,r.quality_status,t.canonical_unit,t.vital_name,b.systolic,b.diastolic FROM vital_reading r JOIN vital_type t USING(vital_type_id) LEFT JOIN blood_pressure_detail b USING(reading_id) WHERE patient_id=%s ORDER BY recorded_at DESC,reading_id DESC"),
            'followups':rows("SELECT followup_id,followup_type,description,assigned_at,due_at,status FROM follow_up WHERE patient_id=%s AND status='OPEN' ORDER BY due_at,followup_id"),
            'schedule':rows("SELECT o.occurrence_id,o.schedule_id,o.due_at,s.vital_type_id,t.vital_name FROM scheduled_reading_occurrence o JOIN monitoring_schedule s USING(schedule_id) JOIN monitoring_plan p USING(plan_id) JOIN vital_type t USING(vital_type_id) WHERE p.patient_id=%s AND o.status='PENDING' AND o.due_at>=now() ORDER BY o.due_at,o.occurrence_id"),
            'notifications':rows("SELECT notification_id,notification_type,priority,title,message,status,created_at,sent_at,read_at FROM notification WHERE recipient_patient_id=%s AND status IN ('SENT','READ') ORDER BY sent_at DESC NULLS LAST,notification_id DESC")}
    elif action=='rls_isolation':
        patient=int(req['patient_id']); other=int(req['other_id'])
        conn.execute('SET LOCAL ROLE vitanex_patient')
        conn.execute("SELECT set_config('app.patient_id',%s,true),set_config('app.clinician_id','',true)",(str(patient),))
        result={table:conn.execute('SELECT count(*) AS n FROM '+table+' WHERE '+column+'=%s',(other,)).fetchone()['n'] for table,column in [('patient','patient_id'),('vital_reading','patient_id'),('notification','recipient_patient_id')]}
    elif action=='portal_fixture':
        patient=int(req['patient_id'])
        tag=req['tag']
        clinician=conn.execute('SELECT clinician_id FROM patient WHERE patient_id=%s',(patient,)).fetchone()['clinician_id']
        plan=conn.execute("INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date,end_date) VALUES (%s,%s,%s,current_date-2,current_date+7) RETURNING plan_id",(patient,clinician,tag)).fetchone()['plan_id']
        schedule=conn.execute("INSERT INTO monitoring_schedule(plan_id,vital_type_id,frequency_type,scheduled_time,expected_source) VALUES (%s,3,'DAILY','08:00','MANUAL') RETURNING schedule_id",(plan,)).fetchone()['schedule_id']
        device=conn.execute("INSERT INTO device(patient_id,device_type,device_name,device_identifier,battery_level) VALUES (%s,'PULSE_OXIMETER',%s,%s,87) RETURNING device_id",(patient,tag,tag)).fetchone()['device_id']
        conn.execute("INSERT INTO device_status_history(device_id,event_type,occurred_at,received_at) SELECT %s,'SYNC_SUCCESS',now()-i*interval '1 minute',now() FROM generate_series(1,53) AS i",(device,))
        conn.execute("INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status) SELECT %s,2,70+i,now()-i*interval '1 minute',now(),'MANUAL','VALID' FROM generate_series(1,53) AS i",(patient,))
        conn.execute("INSERT INTO follow_up(patient_id,clinician_id,followup_type,description,due_at) VALUES (%s,%s,'REMEASURE',%s,now()+interval '1 day')",(patient,clinician,tag))
        result={'plan_id':plan,'schedule_id':schedule,'device_id':device,'tag':tag}
    elif action=='portal_reading':
        result=conn.execute("""SELECT r.*,b.systolic,b.diastolic,st.activity_date,st.total_steps,st.completeness_status,st.activity_type,sl.sleep_start,sl.sleep_end,sl.duration_minutes,sl.session_type FROM vital_reading r LEFT JOIN blood_pressure_detail b USING(reading_id) LEFT JOIN step_aggregate st USING(reading_id) LEFT JOIN sleep_session sl USING(reading_id) WHERE r.reading_id=%s""",(int(req['id']),)).fetchone()
        if result:
            result['contexts']=conn.execute('SELECT context_type,context_value FROM reading_context WHERE reading_id=%s ORDER BY context_type',(int(req['id']),)).fetchall()
    elif action=='portal_snapshot':
        patient=int(req['patient_id'])
        result={
            'plans':conn.execute('SELECT * FROM monitoring_plan WHERE patient_id=%s ORDER BY plan_id',(patient,)).fetchall(),
            'schedules':conn.execute('SELECT s.* FROM monitoring_schedule s JOIN monitoring_plan p USING(plan_id) WHERE p.patient_id=%s ORDER BY s.schedule_id',(patient,)).fetchall(),
            'devices':conn.execute('SELECT * FROM device WHERE patient_id=%s ORDER BY device_id',(patient,)).fetchall(),
            'events':conn.execute('SELECT e.* FROM device_status_history e JOIN device d USING(device_id) WHERE d.patient_id=%s ORDER BY occurred_at DESC,device_event_id DESC',(patient,)).fetchall(),
            'readings':conn.execute('SELECT reading_id,vital_type_id,numeric_value,recorded_at FROM vital_reading WHERE patient_id=%s ORDER BY recorded_at DESC,reading_id DESC',(patient,)).fetchall()}
    elif action=='expire_plan':
        conn.execute('UPDATE monitoring_plan SET end_date=current_date-1 WHERE patient_id=%s',(int(req['patient_id']),))
        result=True
    elif action=='notification_status':
        result=conn.execute('SELECT status,read_at FROM notification WHERE notification_id=%s',(int(req['id']),)).fetchone()
    else: raise RuntimeError('Unknown action')
print(json.dumps(result,default=str))
