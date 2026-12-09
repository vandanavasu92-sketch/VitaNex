"""Phase 4: real FastAPI requests with real PostgreSQL connections, no mocks."""
from integration_support import session, require
from datetime import datetime, timedelta, timezone

def run(s):
    def auth():
        s.call('GET','/health')
        s.fixture()
        s.call('POST','/auth/register/patient',expected=409,json=s.body1)
        s.call('POST','/auth/register/patient',expected=422,json={**s.body1,'email':'invalid'})
        s.call('POST','/auth/login',expected=401,json={'email':s.body1['email'],'password':'incorrect'})
        require(s.one('SELECT password_hash FROM user_account WHERE patient_id=%s',(s.p1,))['password_hash'].startswith('$argon2'),'Hash not Argon2')
    s.step('P4-01 registration, assignment, login, validation, hash',auth)
    def security():
        import jwt, os
        expired=jwt.encode({'sub':str(s.one('SELECT user_id FROM user_account WHERE patient_id=%s',(s.p1,))['user_id']),'role':'PATIENT','exp':datetime.now(timezone.utc)-timedelta(minutes=1)},os.environ['JWT_SECRET_KEY'],algorithm='HS256')
        for path,wrong in [('/patients/me/dashboard',s.ct),('/patients/me',s.ct),('/patients/me/vitals',s.ct),('/patients/me/devices',s.ct),('/patients/me/monitoring-plan',s.ct),('/patients/me/monitoring-schedules',s.ct),('/clinicians/me/dashboard',s.pt1),('/clinicians/me',s.pt1),('/alerts',s.pt1),('/follow-ups',s.pt1),('/my/alerts',s.ct),('/my/notifications',s.ct)]:
            for token in (None,'invalid',wrong): s.call('GET',path,token,401)
        s.call('GET','/patients/me/dashboard',expired,401)
        s.call('GET',f'/clinicians/patients/{s.p1}',s.other_ct,404)
        assigned = s.call('GET', f'/clinicians/patients/{s.p1}', s.ct)
        name = s.one("SELECT first_name || ' ' || last_name AS name FROM clinician WHERE clinician_id=%s", (s.cid,))['name']
        require(assigned['patient_id'] == s.p1 and assigned['clinician_id'] == s.cid
                and assigned['clinician_name'] == name, 'Assigned patient or clinician mismatch')
        s.call('GET','/clinicians/me/dashboard',s.ct)
        s.call('GET','/vitals/types',s.pt1)
    s.step('P4-02 authentication, role isolation and clinician access',security)
    def profile():
        b=s.call('GET','/patients/me',s.pt1)
        require(b['patient_id']==s.p1,'Profile identity mismatch')
        original=s.body1['email']
        new='updated.patient@integration.example.com'
        s.call('PATCH','/patients/me',s.pt1,json={'phone':'555-0101'})
        require(s.call('GET','/patients/me',s.pt1)['phone']=='555-0101','API phone update failed')
        sql='SELECT p.email AS p,u.email AS u,p.phone FROM patient p JOIN user_account u USING(patient_id) WHERE p.patient_id=%s'
        expected={'p':original,'u':original,'phone':'555-0101'}
        require(s.one(sql,(s.p1,))==expected,'Phone persistence or email consistency failed')
        denied=s.call('PATCH','/patients/me',s.pt1,403,json={'email':new,'current_password':s.password,'phone':'555-0102'})
        require(denied.get('detail')=='Demo email change is disabled','Unexpected email rejection reason')
        require(s.one(sql,(s.p1,))==expected,'Rejected update changed database values')
        s.call('POST','/auth/login',expected=401,json={'email':new,'password':s.password})
        s.pt1=s.login(original,'PATIENT',s.p1); s.email=original
        s.call('PATCH','/patients/me',s.pt1,422,json={'first_name':'Forbidden','phone':'555-0103'})
        require(s.one(sql,(s.p1,))==expected,'Protected-field request changed database values')
    s.step('P4-03 phone update, email restriction, rollback and login',profile)
    def empty():
        d=s.dashboard()
        require(d['monitoring_plan'] is None and not d['devices'] and all(x['reading_id'] is None for x in d['latest_vitals']),'New patient not empty')
        s.call('GET','/patients/me/monitoring-plan',s.pt1,404)
        s.call('GET','/patients/me/dashboard?limit=0',s.pt1,422)
    s.step('P4-04 empty dashboard and invalid parameters',empty)
    def monitoring():
        s.monitoring()
        require(s.call('GET','/patients/me/monitoring-plan',s.pt1)['plan_id']==s.plan,'Plan mismatch')
        require(any(x['schedule_id']==s.schedule for x in s.call('GET','/patients/me/monitoring-schedules',s.pt1)),'Schedule missing')
        require(s.dashboard()['monitoring_plan']['plan_id']==s.plan,'Dashboard plan mismatch')
        require({x['device_id'] for x in s.call('GET','/patients/me/devices',s.pt1)}=={s.d1},'Device isolation')
        require(s.call('GET',f'/patients/me/devices/{s.d1}/status-history',s.pt1),'Missing device history')
        s.call('GET',f'/patients/me/devices/{s.d2}/status-history',s.pt1,404)
    s.step('P4-05 real plan, schedule, device and history integration',monitoring)
    def vital():
        s.normal=s.reading(98,10)
        s.device_reading=s.reading(97,5,source='DEVICE',device_id=s.d1)
        rows=s.call('GET','/patients/me/vitals',s.pt1)['items']
        require({s.normal,s.device_reading}<={r['reading_id'] for r in rows},'Missing reading history')
        require(s.call('GET',f'/patients/me/vitals/{s.normal}',s.pt1)['reading_id']==s.normal,'Detail mismatch')
        s.call('GET',f'/patients/me/vitals/{s.normal}',s.pt2,404)
        require(next(x for x in s.dashboard()['latest_vitals'] if x['vital_type_id']==3)['reading_id']==s.device_reading,'Latest reading mismatch')
        before=s.count('SELECT count(*) AS n FROM vital_reading')
        body=dict(vital_type_id=3,numeric_value=97,recorded_at=(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),source='DEVICE',device_id=s.d2)
        s.call('POST','/patients/me/vitals',s.pt1,404,json=body)
        s.call('POST','/patients/me/vitals',s.pt1,422,json={**body,'numeric_value':101})
        require(s.count('SELECT count(*) AS n FROM vital_reading')==before,'Failed request wrote data')
    s.step('P4-06 manual/device reading, history, dashboard, rollback',vital)
    def reassignment():
        old=s.one('SELECT clinician_id FROM patient WHERE patient_id=%s',(s.p2,))['clinician_id']
        s.call('GET',f'/clinicians/patients/{s.p2}',s.ct,404)
        s.db.execute('UPDATE patient SET clinician_id=%s WHERE patient_id=%s',(s.cid,s.p2))
        try:
            require(s.call('GET',f'/clinicians/patients/{s.p2}',s.ct)['patient_id']==s.p2,'New clinician cannot see patient')
            s.call('GET',f'/clinicians/patients/{s.p2}',s.other_ct,404)
            require(s.dashboard(s.pt2)['patient']['clinician_id']==s.cid,'Patient dashboard assignment stale')
        finally:
            s.db.execute('UPDATE patient SET clinician_id=%s WHERE patient_id=%s',(old,s.p2))
    s.step('P4-07 reassignment and RLS access changes (SQL fixture)',reassignment)


if __name__=='__main__':
    with session() as s: run(s)
