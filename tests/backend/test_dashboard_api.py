"""Phase 5 dashboard integration test: real login, route SQL and PostgreSQL.
Run from repository root, against local cloned vitanex only, with workers stopped.
FastAPI TestClient is in-process; no running HTTP server is required.
Baseline tests use the real API login. Additional date/status fixtures use the
same restricted role/RLS SQL inside an admin-owned transaction and roll back.
No permanent table, permission or row changes; sequence values can advance.
"""
import os
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from getpass import getpass
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import traceback

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv



ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
FAILS, REVIEWS = [], []
P, C = '/patients/me/dashboard', '/clinicians/me/dashboard'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run(label, fn):
    try:
        fn()
        print('PASS', label, flush=True)
    except Exception as exc:
        FAILS.append(label)
        print(f'FAIL {label}: {type(exc).__name__}: {exc}', flush=True)
        if not isinstance(exc, AssertionError): traceback.print_exc(limit=8)


def review(message):
    REVIEWS.append(message)
    print('REVIEW:', message, flush=True)


def api(client, path, headers=None, status=200, **kwargs):
    r = client.get(path, headers=headers or {}, **kwargs)
    require(r.status_code == status, f'{path}: expected {status}, got {r.status_code}: {r.text[:350]}')
    return r.json()


def login(client, email, role, ident):
    r = client.post('/auth/login', json={'email':email,'password':getpass(f'{role} {ident} password ({email}): ')})
    require(r.status_code == 200, f'{role} login failed HTTP {r.status_code}')
    body = r.json()
    require(body['role']==role and body[role.lower()+'_id']==ident, 'Unexpected login identity')
    return {'Authorization':'Bearer '+body['access_token']}


def main():
    require((ROOT/'backend/api/dashboard.py').is_file(), 'Run from VitaNex project root')
    load_dotenv(ROOT/'.env')
    require(os.getenv('DB_NAME')=='vitanex' and os.getenv('DB_HOST') in ('localhost','127.0.0.1','::1'),
            'Refusing non-local or non-vitanex database')
    print(f"LOCAL SYNTHETIC DB ONLY: {os.environ['DB_HOST']}:{os.environ['DB_PORT']}/vitanex")
    print('Stop FastAPI and workers; no concurrent writers during tests.')
    require(input('Type YES to continue: ')=='YES', 'Cancelled')
    settings=dict(host=os.environ['DB_HOST'],port=os.environ['DB_PORT'],dbname='vitanex',
                  user=os.getenv('DB_ADMIN_USER','postgres'),password=getpass('Database admin password: '),
                  row_factory=dict_row,connect_timeout=10)
    from fastapi.testclient import TestClient
    from fastapi.encoders import jsonable_encoder
    from backend.main import app
    from backend.db.connection import get_api_connection
    from backend.api import dashboard
    import jwt

    with get_api_connection() as real:
        require(real.execute('SELECT current_database() AS db').fetchone()['db']=='vitanex','Wrong API database')
        for role in ('vitanex_patient','vitanex_clinician','vitanex_auth'):
            with real.transaction(force_rollback=True):
                real.execute('SET LOCAL ROLE '+role)
                require(real.execute('SELECT current_user AS u').fetchone()['u']==role,'Role assumption failed')
        real.rollback()
    print('PASS real API database and role membership')

    with psycopg.connect(**settings,autocommit=True) as db, TestClient(app,raise_server_exceptions=True) as client:
        db.execute("SET TIME ZONE 'UTC'")
        def one(sql,params=()): return db.execute(sql,params).fetchone()
        def rows(sql,params=()): return db.execute(sql,params).fetchall()
        def eq(actual, expected, label):
            require(jsonable_encoder(actual) == jsonable_encoder(expected),f'{label}: response differs from database expectation')
        def ids(items,key): return [x[key] for x in items]
        def scalar(sql,params=()): return next(iter(one(sql,params).values()))
        today=scalar('SELECT CURRENT_DATE')
        p=one('SELECT patient_id,clinician_id,email FROM patient WHERE patient_id=1')
        require(p is not None,'Patient 1 missing')
        pid,cid=p['patient_id'],p['clinician_id']
        c=one('SELECT email FROM clinician WHERE clinician_id=%s',(cid,))
        ph=login(client,p['email'],'PATIENT',pid)
        ch=login(client,c['email'],'CLINICIAN',cid)
        print('PASS real patient and clinician authentication')

        def notification_check(body,role,ident,limit):
            col={'patient':'recipient_patient_id','clinician':'recipient_clinician_id'}[role]
            eq(body['unread_count'],scalar(f"SELECT count(*) FROM notification WHERE {col}=%s AND status='SENT'",(ident,)),'unread count')
            expected=rows(f"SELECT notification_id,patient_id,notification_type,priority,title,message,status,created_at,sent_at,read_at FROM notification WHERE {col}=%s AND status IN ('SENT','READ') ORDER BY sent_at DESC NULLS LAST,notification_id DESC LIMIT %s",(ident,limit))
            eq([{k:v for k,v in row.items() if k!='message'} for row in body['recent']],
               [{k:v for k,v in row.items() if k!='message'} for row in expected],
               'recipient-specific notification metadata and order')
            require(all(row['message'] for row in body['recent']), 'Notification text is unavailable')

        def patient_check(ident,headers,start=None,end=None,limit=5):
            params={'limit':limit}
            if start is not None:
                params.update(adherence_from=start.isoformat(),adherence_to=end.isoformat())
            body=api(client,P,headers,params=params)
            expected=one('''SELECT p.patient_id,p.first_name,p.last_name,c.clinician_id,
                c.first_name AS clinician_first_name,c.last_name AS clinician_last_name,c.specialty AS clinician_specialty
                FROM patient p JOIN clinician c USING(clinician_id) WHERE p.patient_id=%s''',(ident,))
            eq(body['patient'],expected,'patient and assigned clinician')
            # Independent latest-per-type lookup, not dashboard DISTINCT ON.
            latest=rows('''SELECT t.vital_type_id,t.vital_name,t.canonical_unit,v.reading_id,v.numeric_value,
                b.systolic,b.diastolic,v.recorded_at,v.source,v.quality_status FROM vital_type t
                LEFT JOIN LATERAL (SELECT * FROM vital_reading WHERE patient_id=%s AND vital_type_id=t.vital_type_id
                ORDER BY recorded_at DESC,reading_id DESC LIMIT 1) v ON TRUE
                LEFT JOIN blood_pressure_detail b ON b.reading_id=v.reading_id WHERE t.category='CLINICAL' ORDER BY t.vital_type_id''',(ident,))
            require(len(latest)==7,'Expected seven clinical catalog types')
            eq(body['latest_vitals'],latest,'latest vitals and nulls')
            plans=rows('SELECT plan_id,plan_name,start_date,end_date,status FROM monitoring_plan WHERE patient_id=%s ORDER BY start_date DESC,plan_id DESC',(ident,))
            plan=next((v for v in plans if v['status']=='ACTIVE'),plans[0] if plans else None)
            effective=None
            if plan:
                effective=plan['status']
                if effective=='ACTIVE':
                    if plan['start_date']>today: effective='NOT_STARTED'
                    elif plan['end_date'] and plan['end_date']<today: effective='EXPIRED'
                plan['effective_status']=effective
            eq(body['monitoring_plan'],plan,'plan validity/status')
            expected_schedules=[]; expected_next=None
            if effective=='ACTIVE':
                expected_schedules=rows('''SELECT s.schedule_id,s.vital_type_id,t.vital_name,t.canonical_unit,
                    s.frequency_type,s.scheduled_time,s.days_of_week,s.interval_minutes,s.grace_period_minutes,s.expected_source,s.device_id
                    FROM monitoring_schedule s JOIN vital_type t USING(vital_type_id) WHERE s.plan_id=%s AND s.schedule_status='ACTIVE' ORDER BY s.schedule_id''',(plan['plan_id'],))
                expected_next=one('''SELECT o.occurrence_id,o.schedule_id,o.due_at,o.grace_deadline_at,s.vital_type_id,t.vital_name,s.expected_source,s.device_id
                    FROM scheduled_reading_occurrence o JOIN monitoring_schedule s USING(schedule_id) JOIN vital_type t USING(vital_type_id)
                    WHERE s.plan_id=%s AND s.schedule_status='ACTIVE' AND o.status='PENDING' AND o.due_at>=now()
                    AND o.due_at::date>=%s AND (%s::date IS NULL OR o.due_at::date<=%s::date) ORDER BY o.due_at,o.occurrence_id LIMIT 1''',
                    (plan['plan_id'],plan['start_date'],plan['end_date'],plan['end_date']))
            eq(body['monitoring_schedules'],expected_schedules,'current schedules')
            eq(body['next_scheduled_reading'],expected_next,'next scheduled reading')
            start,end=(today-timedelta(days=29),today) if start is None else (start,end)
            counts={r['status']:r['n'] for r in rows('''SELECT o.status,count(*) AS n FROM scheduled_reading_occurrence o
                JOIN monitoring_schedule s USING(schedule_id) JOIN monitoring_plan m USING(plan_id)
                WHERE m.patient_id=%s AND o.due_at::date BETWEEN %s AND %s AND o.due_at<=now() GROUP BY o.status''',(ident,start,end))}
            completed,missed=counts.get('COMPLETED',0),counts.get('MISSED',0)
            n=completed+missed
            eq(body['adherence'],dict(from_date=start,to_date=end,completed=completed,missed=missed,
                pending_due=counts.get('PENDING',0),evaluated=n,percentage=round(100*completed/n,2) if n else None),'adherence')
            devices=rows('SELECT device_id,device_type,device_name,current_status,battery_level,last_sync_at,sync_timeout_minutes FROM device WHERE patient_id=%s ORDER BY device_id',(ident,))
            eq(body['devices'],devices,'owned devices')
            eq(body['device_summary'],dict(total=len(devices),connected=sum(d['current_status']=='CONNECTED' for d in devices)),'device counts')
            eq(body['recent_alerts'],rows('''SELECT a.alert_id,a.vital_type_id,t.vital_name,a.severity,a.status,a.triggered_at,a.last_triggered_at FROM alert a JOIN vital_type t USING(vital_type_id) WHERE a.patient_id=%s AND a.status<>'RESOLVED' ORDER BY a.last_triggered_at DESC,a.alert_id DESC LIMIT %s''',(ident,limit)),'patient alerts')
            stored_followups=rows('''SELECT followup_id,followup_type,description,assigned_at,due_at,status,(due_at<now()) AS is_overdue FROM follow_up WHERE patient_id=%s AND status='OPEN' ORDER BY due_at,followup_id LIMIT %s''',(ident,limit))
            from backend.services.patient_messages import describe_demo_follow_up
            eq(body['open_followups'],[describe_demo_follow_up(row) for row in stored_followups],'patient followups')
            eq(body['recent_readings'],rows('''SELECT v.reading_id,v.vital_type_id,t.vital_name,t.canonical_unit,v.numeric_value,b.systolic,b.diastolic,v.recorded_at,v.source,v.quality_status,sa.total_steps,ss.duration_minutes FROM vital_reading v JOIN vital_type t USING(vital_type_id) LEFT JOIN blood_pressure_detail b ON b.reading_id=v.reading_id LEFT JOIN step_aggregate sa ON sa.reading_id=v.reading_id LEFT JOIN sleep_session ss ON ss.reading_id=v.reading_id WHERE v.patient_id=%s ORDER BY v.recorded_at DESC,v.reading_id DESC LIMIT %s''',(ident,limit)),'recent readings and details')
            all_open=rows("SELECT due_at<CURRENT_TIMESTAMP AS overdue FROM follow_up WHERE patient_id=%s AND status='OPEN'",(ident,))
            eq(body['followup_summary'],dict(open_count=len(all_open),overdue_count=sum(r['overdue'] for r in all_open)),'patient followup counts')
            notification_check(body['notifications'],'patient',ident,limit)
            return body

        def clinician_check(ident,headers,limit=5,start=None,end=None,trend_patient=None,trend_window='7d'):
            params={'limit':limit,'trend_window':trend_window}
            if trend_patient is not None:
                params['trend_patient_id'] = trend_patient
            if start is not None:
                params.update(adherence_from=start.isoformat(),adherence_to=end.isoformat())
            body=api(client,C,headers,params=params)
            eq(body['clinician'],one('SELECT clinician_id,first_name,last_name,email,specialty FROM clinician WHERE clinician_id=%s',(ident,)),'clinician identity')
            patients=rows('SELECT patient_id,first_name,last_name FROM patient WHERE clinician_id=%s',(ident,))
            assigned={r['patient_id']:r for r in patients}
            active={r['patient_id'] for r in rows("SELECT DISTINCT m.patient_id FROM monitoring_plan m JOIN patient p USING(patient_id) WHERE p.clinician_id=%s AND m.status='ACTIVE' AND m.start_date<=CURRENT_DATE AND (m.end_date IS NULL OR m.end_date>=CURRENT_DATE)",(ident,))}
            alerts=rows("SELECT a.* FROM alert a JOIN patient p USING(patient_id) WHERE p.clinician_id=%s AND a.status<>'RESOLVED'",(ident,))
            # Independent Python severity/time ordering of eligible records.
            rank={'CRITICAL':0,'HIGH':1,'MEDIUM':2,'LOW':3}
            alerts.sort(key=lambda a:(rank[a['severity']],a['triggered_at'],a['alert_id']))
            followups=rows("SELECT f.followup_id,(f.due_at<now()) AS overdue,(f.due_at::date=CURRENT_DATE) AS today FROM follow_up f JOIN patient p USING(patient_id) WHERE p.clinician_id=%s AND f.status='OPEN'",(ident,))
            expected=dict(total_patients=len(assigned),patients_with_current_plan=len(active),critical_alerts=sum(a['severity']=='CRITICAL' for a in alerts),overdue_followups=sum(f['overdue'] for f in followups))
            eq(body['summary'],expected,'clinician summary counts')
            eq(body['todays_actions'],dict(alerts_awaiting_acknowledgement=sum(a['status']=='NEW' for a in alerts),overdue_followups=expected['overdue_followups'],followups_due_today=sum(f['today'] for f in followups),unread_notifications=scalar("SELECT count(*) FROM notification WHERE recipient_clinician_id=%s AND status='SENT'",(ident,))),'clinician daily action counts')
            require(len(body['priority_attention'])==min(limit,len(alerts)),'priority list count')
            for item,a in zip(body['priority_attention'],alerts):
                ev=one('SELECT evidence_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at FROM alert_evidence WHERE alert_id=%s ORDER BY evaluated_at DESC,evidence_id DESC LIMIT 1',(a['alert_id'],))
                rule=one('SELECT rule_type,measured_component,low_limit,high_limit FROM alert_rule WHERE rule_id=%s',(ev['rule_id'] if ev else a['primary_rule_id'],))
                catalog=one('SELECT vital_name,canonical_unit FROM vital_type WHERE vital_type_id=%s',(a['vital_type_id'],))
                patient=assigned[a['patient_id']]
                evidence={k:ev[k] if ev else None for k in ('evidence_id','reading_id','evidence_type','observed_value','evaluated_at')}
                expected_item={k:a[k] for k in ('alert_id','patient_id','vital_type_id','severity','status','triggered_at','last_triggered_at')}
                expected_item.update(patient_name=patient['first_name']+' '+patient['last_name'],**catalog,**rule,**evidence,reason_type=ev['evidence_type'] if ev else rule['rule_type'])
                eq(item,expected_item,'priority evidence/ordering/assignment')
            start,end=(today-timedelta(days=29),today) if start is None else (start,end)
            # Group by stored status, rather than duplicating the API's FILTER query.
            counts={r['status']:r['n'] for r in rows("""SELECT o.status,count(*) AS n FROM scheduled_reading_occurrence o
                JOIN monitoring_schedule s USING(schedule_id) JOIN monitoring_plan m USING(plan_id)
                JOIN patient p ON p.patient_id=m.patient_id WHERE p.clinician_id=%s
                AND o.due_at::date BETWEEN %s AND %s AND o.due_at<=now() GROUP BY o.status""",(ident,start,end))}
            completed,missed=counts.get('COMPLETED',0),counts.get('MISSED',0)
            evaluated=completed+missed
            eq(body['monitoring_adherence'],dict(from_date=start,to_date=end,completed=completed,missed=missed,pending_due=counts.get('PENDING',0),evaluated=evaluated,percentage=round(100*completed/evaluated,2) if evaluated else None),'overall occurrence-weighted adherence and null handling')
            eq(body['trend_window'],trend_window,'requested trend window')
            eq(sorted(r['patient_id'] for r in body['trend_patients']), sorted(assigned), 'trend patient options')
            selected=body['trend_patient_id']
            if not assigned:
                eq(selected,None,'empty trend selection')
                eq(body['monitoring_trends'],{'spo2':None,'blood_pressure':None},'empty trend data')
                return body
            require(selected in assigned,'trend patient must be assigned')
            if trend_patient is not None:
                eq(selected,trend_patient,'explicit trend selection')
            window={'24h':timedelta(days=1),'7d':timedelta(days=7),'30d':timedelta(days=30)}[trend_window]
            for key,vtid in (('spo2',3),('blood_pressure',1)):
                trend=body['monitoring_trends'][key]
                end_at=datetime.fromisoformat(trend['to_at'])
                start_at=datetime.fromisoformat(trend['from_at'])
                require(end_at-start_at==window,'incorrect rolling UTC window')
                eq(trend['patient_id'],selected,'same patient in both charts')
                eq(trend['alert_id'],None,'trends are independent of alert evidence')
                points=rows("""SELECT v.reading_id,v.recorded_at,v.numeric_value,b.systolic,b.diastolic
                    FROM vital_reading v LEFT JOIN blood_pressure_detail b USING(reading_id) WHERE v.patient_id=%s AND v.vital_type_id=%s
                    AND v.quality_status='VALID' AND v.recorded_at BETWEEN %s AND %s ORDER BY v.recorded_at,v.reading_id""",(selected,vtid,start_at,end_at))
                eq(trend['readings'],points[-200:],key+' valid readings, components and order')
                eq(trend['truncated'],len(points)>200,key+' truncation')
                latest=scalar("""SELECT max(recorded_at) FROM vital_reading WHERE patient_id=%s AND vital_type_id=%s
                    AND quality_status='VALID' AND recorded_at<=%s""",(selected,vtid,end_at))
                eq(trend['last_reading_at'],latest,key+' last available valid reading')
                catalog=one('SELECT vital_name,canonical_unit FROM vital_type WHERE vital_type_id=%s',(vtid,))
                eq({key:trend[key] for key in catalog},catalog,'trend catalog')
            return body

        # Independently check database-level RLS, not merely endpoint WHERE clauses.
        foreign=one('SELECT patient_id FROM patient WHERE clinician_id<>%s ORDER BY patient_id LIMIT 1',(cid,))
        if foreign:
            foreign_id=foreign['patient_id']
            def rls_check(role,ident):
                with get_api_connection() as real, real.transaction(), real.cursor() as cur:
                    cur.execute('SET LOCAL ROLE vitanex_'+role)
                    for key in ('patient','clinician'):
                        cur.execute("SELECT set_config(%s,%s,true)",('app.'+key+'_id',str(ident) if role==key else ''))
                    for table,field in (('patient','patient_id'),('vital_reading','reading_id'),
                                        ('device','device_id'),('monitoring_plan','plan_id'),
                                        ('alert','alert_id'),('follow_up','followup_id')):
                        cur.execute(f'SELECT {field} FROM public.{table} WHERE patient_id=%s LIMIT 1',(foreign_id,))
                        require(cur.fetchone() is None,'Foreign row visible in '+table)
                    cur.execute('SELECT notification_id FROM public.notification WHERE recipient_patient_id=%s LIMIT 1',(foreign_id,))
                    require(cur.fetchone() is None,'Foreign recipient notification visible')
                    if role=='clinician':
                        cur.execute('SELECT e.evidence_id FROM public.alert_evidence e JOIN public.alert a USING(alert_id) WHERE a.patient_id=%s LIMIT 1',(foreign_id,))
                        require(cur.fetchone() is None,'Foreign alert evidence visible')
                        cur.execute('SELECT r.rule_id FROM public.alert_rule r JOIN public.monitoring_plan m USING(plan_id) WHERE m.patient_id=%s LIMIT 1',(foreign_id,))
                        require(cur.fetchone() is None,'Foreign alert rule visible')
                        cur.execute('SELECT n.notification_id FROM public.notification n JOIN public.patient p USING(patient_id) WHERE n.recipient_clinician_id=p.clinician_id AND p.patient_id=%s LIMIT 1',(foreign_id,))
                        require(cur.fetchone() is None,'Foreign clinician notification visible')
            run('patient direct database RLS: foreign patient data hidden',lambda:rls_check('patient',pid))
            run('clinician direct database RLS: unassigned patient data hidden',lambda:rls_check('clinician',cid))
        else: review('No patient assigned to another clinician; foreign-patient RLS fixture unavailable')

        for path,good,bad in ((P,ph,ch),(C,ch,ph)):
            run(path+' no token',lambda path=path:api(client,path,status=401))
            run(path+' wrong role',lambda path=path,bad=bad:api(client,path,bad,401))
            run(path+' invalid token',lambda path=path:api(client,path,{'Authorization':'Bearer invalid.jwt.token'},401))
            def expired(path=path,good=good):
                payload=jwt.decode(good['Authorization'].split(' ',1)[1],os.environ['JWT_SECRET_KEY'],algorithms=['HS256'])
                payload['exp']=1
                token=jwt.encode(payload,os.environ['JWT_SECRET_KEY'],algorithm='HS256')
                api(client,path,{'Authorization':'Bearer '+token},401)
            run(path+' expired token',expired)
            for value in ('0','21','abc'):
                run(path+' invalid limit '+value,lambda path=path,good=good,value=value:api(client,path,good,422,params={'limit':value}))
        for path,headers in ((P,ph),(C,ch)):
            for params in ({'adherence_from':'invalid'}, {'adherence_from':'2026-09-01'},
                           {'adherence_from':'2026-09-16','adherence_to':'2026-09-01'},
                           {'adherence_from':'2020-01-01','adherence_to':'2026-09-01'},
                           {'adherence_from':today.isoformat(),'adherence_to':(today+timedelta(days=1)).isoformat()}):
                run(path+' invalid adherence range '+str(params),lambda path=path,headers=headers,params=params:api(client,path,headers,422,params=params))
        run('patient dashboard default: all fields vs database',lambda:patient_check(pid,ph))
        run('patient dashboard historical September window',lambda:patient_check(pid,ph,date(2026,9,1),date(2026,9,16)))
        run('patient dashboard one-day adherence window',lambda:patient_check(pid,ph,today,today))
        run('patient dashboard list limit 1',lambda:patient_check(pid,ph,limit=1))
        run('patient dashboard list limit 20',lambda:patient_check(pid,ph,limit=20))
        run('clinician dashboard default: all fields and assignment isolation',lambda:clinician_check(cid,ch))
        run('clinician dashboard historical September adherence and trends',lambda:clinician_check(cid,ch,start=date(2026,9,1),end=date(2026,9,16)))
        run('clinician dashboard one-day adherence window',lambda:clinician_check(cid,ch,start=today,end=today))
        run('clinician dashboard list limit 1',lambda:clinician_check(cid,ch,1))
        run('clinician dashboard list limit 20',lambda:clinician_check(cid,ch,20))

        empty=one('''SELECT p.patient_id,p.email FROM patient p JOIN user_account u ON u.patient_id=p.patient_id
            WHERE u.role='PATIENT' AND u.account_status='ACTIVE' AND p.patient_id<>%s
            AND NOT EXISTS (SELECT 1 FROM vital_reading v WHERE v.patient_id=p.patient_id)
            AND NOT EXISTS (SELECT 1 FROM monitoring_plan m WHERE m.patient_id=p.patient_id)
            ORDER BY (p.patient_id=3001) DESC,p.patient_id LIMIT 1''',(pid,))
        if empty:
            if input(f"Test empty patient {empty['email']} (type YES, otherwise skip): ")=='YES':
                eh=login(client,empty['email'],'PATIENT',empty['patient_id'])
                def empty_case():
                    body=patient_check(empty['patient_id'],eh)
                    require(body['monitoring_plan'] is None and body['next_scheduled_reading'] is None,'Unexpected plan')
                    require(all(v['reading_id'] is None for v in body['latest_vitals']),'Unexpected vital reading')
                    require(body['adherence']['percentage'] is None,'Empty adherence must be null')
                run('new patient / no data / cross-patient isolation',empty_case)
            else: review('Empty patient login skipped')
        else: review('No empty patient account; register one and rerun')

        # Fixture tests: use real role setup/SQL, but redirect only dashboard connection
        # to this rollback transaction. Authentication still uses actual API login.
        @contextmanager
        def fixture_connection():
            with db.transaction():
                yield db
                db.execute('RESET ROLE')
                db.execute("SELECT set_config('app.patient_id','',true),set_config('app.clinician_id','',true)")

        def isolated_dashboard_fixture():
            # Auth is tested above with real tokens. Only this synthetic fixture
            # overrides identity; the endpoint still uses the real restricted role/RLS.
            suffix=uuid4().hex
            with db.transaction(force_rollback=True):
                fixture_cid=scalar("INSERT INTO clinician(first_name,last_name,email) VALUES ('Dashboard','Fixture',%s) RETURNING clinician_id",('dashboard.clinician.'+suffix+'@example.com',))
                identities={dashboard.get_current_clinician:lambda:fixture_cid}
                with patch.object(dashboard,'get_api_connection',fixture_connection), patch.dict(app.dependency_overrides,identities):
                    empty_body=clinician_check(fixture_cid,{})
                    require(empty_body['summary']['total_patients']==0 and empty_body['priority_attention']==[],'Empty clinician must have no assigned patients/alerts')
                    require(all(v is None for v in empty_body['monitoring_trends'].values()),'Empty clinician trends must be null')
                    require(empty_body['monitoring_adherence']['percentage'] is None,'Empty clinician adherence must be null')
                    new_ids=[]
                    for n in (1,2):
                        new_ids.append(scalar("INSERT INTO patient(clinician_id,first_name,last_name,date_of_birth,email) VALUES (%s,'Dashboard','Fixture',DATE '1990-01-01',%s) RETURNING patient_id",(fixture_cid,f'dashboard.patient.{n}.{suffix}@example.com')))
                    p1,p2=new_ids
                    with patch.dict(app.dependency_overrides,{dashboard.get_current_patient:lambda:p1}):
                        no_data=patient_check(p1,{})
                        require(all(v['reading_id'] is None for v in no_data['latest_vitals']),'Empty patient leaked readings')
                        require(no_data['adherence']['percentage'] is None and no_data['monitoring_plan'] is None,'Empty patient plan/adherence incorrect')
                    # One valid SpO2 and BP plus a newer invalid SpO2; the graph must
                    # pick valid points and must not invent an alert for fallback.
                    t=scalar("SELECT (CURRENT_DATE-3+TIME '08:00')::timestamptz")
                    spo=scalar("""INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status)
                        VALUES (%s,3,96,%s,now(),'MANUAL','VALID') RETURNING reading_id""",(p1,t))
                    bp=scalar("""INSERT INTO vital_reading(patient_id,vital_type_id,recorded_at,received_at,source,quality_status)
                        VALUES (%s,1,%s,now(),'MANUAL','VALID') RETURNING reading_id""",(p2,t))
                    db.execute('INSERT INTO blood_pressure_detail(reading_id,systolic,diastolic) VALUES (%s,120,78)',(bp,))
                    db.execute("""INSERT INTO vital_reading(patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status)
                        VALUES (%s,3,99,%s,now(),'MANUAL','INVALID')""",(p1,t+timedelta(hours=1)))
                    for patient,vt,matched in ((p1,3,spo),(p2,1,bp)):
                        plan_id=scalar("""INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date,end_date,status)
                            VALUES (%s,%s,'Dashboard fixture',CURRENT_DATE-10,CURRENT_DATE+10,'ACTIVE') RETURNING plan_id""",(patient,fixture_cid))
                        schedule_id=scalar("""INSERT INTO monitoring_schedule(plan_id,vital_type_id,frequency_type,scheduled_time,grace_period_minutes,expected_source)
                            VALUES (%s,%s,'DAILY',TIME '08:00',30,'MANUAL') RETURNING schedule_id""",(plan_id,vt))
                        db.execute("""INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at,status,matched_reading_id,completed_at)
                            VALUES (%s,%s,%s,'COMPLETED',%s,%s)""",(schedule_id,t,t+timedelta(minutes=30),matched,t))
                        if patient==p1:
                            for days in (1,2):
                                due=t+timedelta(days=days)
                                db.execute("""INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at,status,missed_at)
                                    VALUES (%s,%s,%s,'MISSED',%s)""",(schedule_id,due,due+timedelta(minutes=30),due+timedelta(hours=1)))
                        else:
                            due=t+timedelta(days=1)
                            db.execute("INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at,status) VALUES (%s,%s,%s,'PENDING')",(schedule_id,due,due+timedelta(minutes=30)))
                            # Future pending slot must not enter today's due denominator.
                            due=t+timedelta(days=4)
                            db.execute("INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at,status) VALUES (%s,%s,%s,'PENDING')",(schedule_id,due,due+timedelta(minutes=30)))
                    b=clinician_check(fixture_cid,{})
                    require(b['summary']['total_patients']==2 and b['summary']['patients_with_current_plan']==2,'Wrong isolated counts')
                    ad=b['monitoring_adherence']
                    require((ad['completed'],ad['missed'],ad['pending_due'],ad['percentage'])==(2,2,1,50.0),'Adherence must be occurrence-weighted; pending excluded')
                    require(b['trend_patient_id']==p1,'Default tie must use the lower patient ID')
                    require(b['monitoring_trends']['spo2']['anchor_reading_id']==spo,'Default SpO2 reading missing')
                    b=clinician_check(fixture_cid,{},trend_patient=p2)
                    require(b['monitoring_trends']['blood_pressure']['anchor_reading_id']==bp,'Selected BP reading missing')
                    require(not b['monitoring_trends']['spo2']['readings'],'Selected patient must not show another patient’s SpO2')
                    plan_id=scalar('SELECT plan_id FROM monitoring_plan WHERE patient_id=%s',(p1,))
                    rule_id=scalar("""INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,low_limit,severity)
                        VALUES (%s,3,'THRESHOLD',97,'HIGH') RETURNING rule_id""",(plan_id,))
                    alert_id=scalar("""INSERT INTO alert(patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at)
                        VALUES (%s,3,%s,%s,'HIGH',%s,%s) RETURNING alert_id""",(p1,rule_id,fixture_cid,t,t))
                    b=clinician_check(fixture_cid,{},trend_patient=p1)
                    require(b['priority_attention'][0]['evidence_id'] is None,'No-evidence alert handling')
                    historical_spo=scalar("""INSERT INTO vital_reading
                        (patient_id,vital_type_id,numeric_value,recorded_at,received_at,source)
                        VALUES (%s,3,96,%s,now(),'MANUAL') RETURNING reading_id""",(p1,t-timedelta(days=60)))
                    db.execute("""INSERT INTO alert_evidence(alert_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at)
                        VALUES (%s,%s,%s,'THRESHOLD',96,%s)""",(alert_id,historical_spo,rule_id,t))
                    b=clinician_check(fixture_cid,{},trend_patient=p1)
                    trend=b['monitoring_trends']['spo2']
                    require(trend['anchor_reading_id']==spo and trend['low_limit']==97,'Recent reading and current threshold required')
                    require(b['priority_attention'][0]['reading_id']==historical_spo,'Historical evidence must remain in priority attention')
            require(scalar('SELECT count(*) FROM clinician WHERE clinician_id=%s',(fixture_cid,))==0,'Fixture clinician was not rolled back')
        run('rollback fixture: empty dashboards, assigned-patient isolation, weighted adherence, pending exclusions, current trends and separate historical alert evidence',isolated_dashboard_fixture)

        plan=one("SELECT plan_id,start_date,end_date,status FROM monitoring_plan WHERE patient_id=%s AND status='ACTIVE'",(pid,))
        require(plan is not None,'Patient 1 needs a stored ACTIVE plan for fixture tests')
        plan_id=plan['plan_id']
        original=plan.copy()
        schedule=one("SELECT schedule_id,scheduled_time,grace_period_minutes FROM monitoring_schedule WHERE plan_id=%s AND schedule_status='ACTIVE' AND frequency_type='DAILY' ORDER BY schedule_id LIMIT 1",(plan_id,))
        require(schedule is not None,'Fixture needs an active daily schedule')
        sid=schedule['schedule_id']
        def fixture_case(label, setup, expected_status, expected_next=None):
            def case():
                with db.transaction(force_rollback=True):
                    setup()
                    before=one('SELECT plan_id,start_date,end_date,status FROM monitoring_plan WHERE plan_id=%s',(plan_id,))
                    with patch.object(dashboard,'get_api_connection',fixture_connection):
                        body=patient_check(pid,ph)
                        require(body['monitoring_plan']['effective_status']==expected_status,'Unexpected effective status')
                        if expected_next is not None:
                            require(body['next_scheduled_reading'] is not None and body['next_scheduled_reading']['occurrence_id']==expected_next(),'Wrong future occurrence')
                        elif expected_status!='ACTIVE': require(body['next_scheduled_reading'] is None,'Noncurrent plan returned future reading')
                        clinician_check(cid,ch,start=date(2026,9,1),end=date(2026,9,16))
                    eq(one('SELECT plan_id,start_date,end_date,status FROM monitoring_plan WHERE plan_id=%s',(plan_id,)),before,'dashboard did not update stored plan')
                eq(one('SELECT plan_id,start_date,end_date,status FROM monitoring_plan WHERE plan_id=%s',(plan_id,)),original,'plan restored')
            run(label,case)
        fixture_case('expired stored ACTIVE plan (no status write by dashboard)',lambda:db.execute("UPDATE monitoring_plan SET start_date=LEAST(start_date,CURRENT_DATE-1),end_date=CURRENT_DATE-1 WHERE plan_id=%s",(plan_id,)),'EXPIRED')
        fixture_case('completed plan and clinician count',lambda:db.execute("UPDATE monitoring_plan SET status='COMPLETED' WHERE plan_id=%s",(plan_id,)),'COMPLETED')
        fixture_case('cancelled plan and clinician count',lambda:db.execute("UPDATE monitoring_plan SET status='CANCELLED' WHERE plan_id=%s",(plan_id,)),'CANCELLED')
        fixture_case('future plan not started',lambda:db.execute("UPDATE monitoring_plan SET start_date=CURRENT_DATE+1,end_date=CURRENT_DATE+10 WHERE plan_id=%s",(plan_id,)),'NOT_STARTED')
        inserted=[]
        def valid_fixture():
            db.execute('UPDATE monitoring_plan SET start_date=LEAST(start_date,CURRENT_DATE-1),end_date=NULL WHERE plan_id=%s',(plan_id,))
            # Existing synthetic fixture has no future occurrence. If this has changed,
            # do not assume our inserted reading is the earliest; oracle still checks.
            existing=scalar("SELECT count(*) FROM scheduled_reading_occurrence o JOIN monitoring_schedule s USING(schedule_id) WHERE s.plan_id=%s AND s.schedule_status='ACTIVE' AND o.status='PENDING' AND o.due_at>=now()",(plan_id,))
            require(existing==0,'Expected no preexisting future occurrences for deterministic fixture')
            for days in (1,2,-1):
                row=one('''INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at,status)
                    SELECT %s,(CURRENT_DATE+%s::integer+%s::time)::timestamptz,
                    (CURRENT_DATE+%s::integer+%s::time)::timestamptz+make_interval(mins=>%s),'PENDING'
                    RETURNING occurrence_id''',(sid,days,schedule['scheduled_time'],days,schedule['scheduled_time'],schedule['grace_period_minutes']))
                inserted.append(row['occurrence_id'])
        fixture_case('valid plan / earliest future reading / pending excluded from adherence',valid_fixture,'ACTIVE',lambda:inserted[0])
        def no_future_setup():
            # Simulate a plan shortened after future slots were generated.
            valid_fixture()
            db.execute('UPDATE monitoring_plan SET start_date=LEAST(start_date,CURRENT_DATE),end_date=CURRENT_DATE WHERE plan_id=%s',(plan_id,))
            require(scalar("SELECT count(*) FROM scheduled_reading_occurrence o JOIN monitoring_schedule s USING(schedule_id) WHERE s.plan_id=%s AND s.schedule_status='ACTIVE' AND o.status='PENDING' AND o.due_at>=now() AND o.due_at::date<=CURRENT_DATE",(plan_id,))==0,'Fixture requires no future occurrence today')
        def no_future_case():
            with db.transaction(force_rollback=True):
                no_future_setup()
                with patch.object(dashboard,'get_api_connection',fixture_connection):
                    body=patient_check(pid,ph)
                    require(body['monitoring_plan']['effective_status']=='ACTIVE' and body['next_scheduled_reading'] is None,'End date inclusive / out-of-plan future reading must be ignored')
        run('valid plan ending today / no future occurrences',no_future_case)
        eq(one('SELECT plan_id,start_date,end_date,status FROM monitoring_plan WHERE plan_id=%s',(plan_id,)),original,'final plan restored')
        print('PASS original monitoring plan restored; fixture transactions rolled back')
        print('NOTE: fixture tests substitute only dashboard DB connection; baseline tests used actual API connection.')
    print(f'SUMMARY: {len(FAILS)} failed checks; {len(REVIEWS)} review items.')
    if FAILS: print('Failed checks:', '; '.join(FAILS))
    if REVIEWS: print('Review items:', '; '.join(REVIEWS))
    return 1 if FAILS else 0


if __name__=='__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print(f'ABORT: {type(exc).__name__}: {exc}')
        sys.exit(1)
