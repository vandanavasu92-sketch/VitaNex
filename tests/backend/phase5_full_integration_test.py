"""Phase 5: committed cross-module workflows, with actual worker credentials."""
import os
from datetime import datetime, timedelta, timezone
from integration_support import session, require
from phase4_full_integration_test import run as phase4

def run(s, password_reset_test=None):
    from backend.services.alert_engine import evaluate_recent_readings
    from backend.services.notification_worker import (create_followup_notifications, create_reading_overdue_notifications, dispatch_pending_notifications, escalate_unacknowledged_critical_alerts)
    from backend.services.worker_db import worker_connection
    def worker():
        with worker_connection() as (_,cur):
            cur.execute('SELECT current_database() AS db,current_user AS role')
            row=cur.fetchone()
            require(row['db']==os.environ['DB_NAME'] and row['role']=='vitanex_service','Wrong worker database or role')
    s.step('P5-01 worker connection and role',worker)
    def reset():
        body=dict(account_type='PATIENT',account_id=s.p1,email=s.email,first_name='Integration',last_name='Patient1',date_of_birth='1990-01-01',new_password=s.password+'-new',confirm_password=s.password+'-new')
        old=os.environ.get('VITANEX_LOCAL_RESET_DEMO')
        try:
            os.environ['VITANEX_LOCAL_RESET_DEMO']='false'
            s.call('POST','/auth/forgot-password/reset',expected=403,json=body)
            os.environ['VITANEX_LOCAL_RESET_DEMO']='true'
            s.call('POST','/auth/forgot-password/reset',expected=400,json={**body,'last_name':'Wrong'})
            s.call('POST','/auth/forgot-password/reset',json=body)
            s.call('POST','/auth/login',expected=401,json={'email':s.email,'password':s.password})
            s.pt1=s.login(s.email,'PATIENT',s.p1,body['new_password'])
        finally:
            if old is None: os.environ.pop('VITANEX_LOCAL_RESET_DEMO',None)
            else: os.environ['VITANEX_LOCAL_RESET_DEMO']=old

    if password_reset_test is None:
        s.step('P5-02 demo password reset to login', reset)
    else:
        s.step(
            'P5-02 cloud password reset restrictions',
            lambda: password_reset_test(s)
        )

    def alert():
        s.rule=s.one("INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,low_limit,severity,escalation_delay_minutes) VALUES (%s,3,'THRESHOLD',92,'CRITICAL',30) RETURNING rule_id",(s.plan,))['rule_id']
        evaluate_recent_readings()
        require(s.count('SELECT count(*) AS n FROM alert')==0,'Normal reading generated alert')
        s.abnormal=s.reading(88,90)
        evaluate_recent_readings()
        a=s.one('SELECT * FROM alert WHERE primary_rule_id=%s',(s.rule,))
        require(a and a['patient_id']==s.p1 and a['status']=='NEW','Missing NEW alert'); s.alert=a['alert_id']
        require(s.count('SELECT count(*) AS n FROM alert_evidence WHERE alert_id=%s AND reading_id=%s',(s.alert,s.abnormal))==1,'Missing evidence')
        require(s.call('GET',f'/alerts/{s.alert}',s.ct)['alert']['alert_id']==s.alert,'Clinician alert missing')
        s.call('GET',f'/alerts/{s.alert}',s.other_ct,404)
        require(any(x['alert_id']==s.alert for x in s.call('GET','/my/alerts',s.pt1)),'Patient alert missing')
        require(not s.call('GET','/my/alerts',s.pt2),'Foreign patient alert visible')
        evaluate_recent_readings()
        require(s.count('SELECT count(*) AS n FROM alert_evidence WHERE alert_id=%s',(s.alert,))==1,'Duplicate evidence')
        require(s.count("SELECT count(*) AS n FROM notification WHERE alert_id=%s AND notification_type='CLINICAL_ALERT'",(s.alert,))==2,'Alert recipient count')
    s.step('P5-03 normal/abnormal readings, evaluator, alert, isolation, idempotency',alert)
    def notify():
        require(escalate_unacknowledged_critical_alerts()==1,'Expected critical escalation')
        require(escalate_unacknowledged_critical_alerts()==0,'Duplicate escalation')
        require(not s.call('GET','/my/notifications',s.pt1),'Pending notification visible')
        n=s.one("SELECT notification_id FROM notification WHERE alert_id=%s AND recipient_patient_id=%s",(s.alert,s.p1))['notification_id']; s.notification=n
        s.call('PATCH',f'/my/notifications/{n}/read',s.pt1,404)
        require(dispatch_pending_notifications()==3,'Expected two alert and one escalation notification')
        require(dispatch_pending_notifications()==0,'Repeated dispatch changed rows')
        require(n in {x['notification_id'] for x in s.call('GET','/my/notifications',s.pt1)},'Missing inbox delivery')
        require(len(s.call('GET','/notifications',s.ct))==2,'Missing clinician delivery')
        require(not s.call('GET','/notifications',s.pt2),'Foreign inbox visible')
        s.call('PATCH',f'/notifications/{n}/read',s.pt2,404)
        before=s.dashboard()['notifications']['unread_count']
        first=s.call('PATCH',f'/my/notifications/{n}/read',s.pt1)
        require(first['status']=='READ','Not read')
        require(s.call('PATCH',f'/notifications/{n}/read',s.pt1)==first,'Repeated read changed timestamp')
        require(s.dashboard()['notifications']['unread_count']==before-1,'Unread count not synchronized')
    s.step('P5-04 escalation, dispatch, both inboxes, read and unread count',notify)
    def clinical():
        review=dict(review_outcome='FOLLOW_UP_REQUIRED',review_summary='Integration review')
        s.call('POST',f'/alerts/{s.alert}/reviews',s.ct,409,json=review)
        s.call('POST',f'/alerts/{s.alert}/status',s.ct,409,json={'new_status':'RESOLVED'})
        s.call('POST',f'/alerts/{s.alert}/status',s.ct,201,json={'new_status':'ACKNOWLEDGED'})
        rid=s.call('POST',f'/alerts/{s.alert}/reviews',s.ct,201,json=review)['review_id']
        require(s.one('SELECT status FROM alert WHERE alert_id=%s',(s.alert,))['status']=='IN_REVIEW','Review did not update alert')
        note=s.call('POST',f'/patients/{s.p1}/notes',s.ct,201,json=dict(review_id=rid,note_type='ASSESSMENT',note_text='Integration note',note_details={'test':True}))
        require(s.one('SELECT review_id FROM clinical_note WHERE note_id=%s',(note['note_id'],))['review_id']==rid,'Note link mismatch')
        f=s.call('POST','/follow-ups',s.ct,201,json=dict(patient_id=s.p1,review_id=rid,followup_type='REMEASURE',description='Repeat reading',due_at=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()))
        s.followup=f['followup_id']
        require(any(x['followup_id']==s.followup for x in s.call('GET','/my/follow-ups',s.pt1)),'Patient follow-up missing')
        require(any(x['followup_id']==s.followup for x in s.dashboard()['open_followups']),'Dashboard follow-up missing')
        s.call('PATCH',f'/follow-ups/{s.followup}',s.other_ct,404,json={'status':'COMPLETED'})
        s.call('POST',f'/alerts/{s.alert}/status',s.ct,201,json={'new_status':'RESOLVED'})
    s.step('P5-05 acknowledgement, review, note, follow-up and resolution',clinical)
    def followup():
        require(create_followup_notifications()==2,'Expected reminder for both recipients')
        require(create_followup_notifications()==0,'Duplicate reminders')
        require(dispatch_pending_notifications()==2,'Reminder dispatch')
        ids={r['notification_id'] for r in s.rows('SELECT notification_id FROM notification WHERE followup_id=%s AND recipient_patient_id=%s',(s.followup,s.p1))}
        require(ids and ids<={r['notification_id'] for r in s.call('GET','/my/notifications',s.pt1)},'Reminder not in inbox')
        s.call('PATCH',f'/follow-ups/{s.followup}',s.ct,json={'status':'COMPLETED'})
        require(not s.dashboard()['open_followups'],'Completed follow-up still open')
    s.step('P5-06 reminder dispatch, duplicate prevention and follow-up completion',followup)
    def missed():
        s.occ=s.one("INSERT INTO scheduled_reading_occurrence(schedule_id,due_at,grace_deadline_at,status,missed_at) VALUES (%s,now()-interval '3 hours',now()-interval '150 minutes','MISSED',now()-interval '2 hours') RETURNING occurrence_id",(s.schedule,))['occurrence_id']
        require(create_reading_overdue_notifications()=={'patient_overdue_notifications':1,'clinician_escalations':1},'Missed reading notifications missing')
        require(not any(create_reading_overdue_notifications().values()),'Duplicate overdue notification')
        require(dispatch_pending_notifications()==2,'Overdue dispatch')
        for col,token,path in [('recipient_patient_id',s.pt1,'/my/notifications'),('recipient_clinician_id',s.ct,'/notifications')]:
            ids={r['notification_id'] for r in s.rows(f'SELECT notification_id FROM notification WHERE occurrence_id=%s AND {col} IS NOT NULL',(s.occ,))}
            require(len(ids)==1 and ids<={r['notification_id'] for r in s.call('GET',path,token)},'Overdue inbox delivery missing')
        before=s.dashboard()['adherence']
        from psycopg.errors import RaiseException

        # A measurement taken after the grace deadline cannot
        # satisfy an earlier scheduled occurrence.
        outside_window = s.reading(98, 1)

        try:
            with s.db.transaction():
                s.db.execute(
                    "UPDATE scheduled_reading_occurrence "
                    "SET status='COMPLETED', matched_reading_id=%s, "
                    "completed_at=now() WHERE occurrence_id=%s",
                    (outside_window, s.occ),
                )
        except RaiseException as exc:
            require(
                "does not satisfy occurrence monitoring requirements"
                in str(exc),
                "Unexpected database integrity error",
            )
        else:
            raise AssertionError(
                "Out-of-window reading was incorrectly accepted"
            )

        require(
            s.one(
                "SELECT status FROM scheduled_reading_occurrence "
                "WHERE occurrence_id=%s",
                (s.occ,),
            )["status"] == "MISSED",
            "Rejected reading changed occurrence status",
        )

        # Simulate delayed submission of a measurement that was
        # actually taken within the scheduled measurement window.
        slot = s.one(
            "SELECT due_at, grace_deadline_at "
            "FROM scheduled_reading_occurrence "
            "WHERE occurrence_id=%s",
            (s.occ,),
        )

        recorded_at = slot["due_at"] + (
            slot["grace_deadline_at"] - slot["due_at"]
        ) / 2

        late = s.reading(98, recorded_at=recorded_at.isoformat())

        s.db.execute(
            "UPDATE scheduled_reading_occurrence "
            "SET status='COMPLETED', matched_reading_id=%s, "
            "completed_at=now() WHERE occurrence_id=%s",
            (late, s.occ),
        )
        after=s.dashboard()['adherence']
        require(after['completed']==before['completed']+1 and after['missed']==before['missed']-1,'Adherence reconciliation mismatch')
    s.step('P5-07 missed reading, both inboxes, late reconciliation (SQL fixture)',missed)
    def expiry():
        s.db.execute("UPDATE monitoring_plan SET end_date=current_date-1 WHERE plan_id=%s",(s.plan,))
        require(s.dashboard()['monitoring_plan']['effective_status']=='EXPIRED' and not s.dashboard()['monitoring_schedules'],'Expiry display mismatch')
        # Existing monitoring endpoint uses stored ACTIVE status. Report, do not prescribe policy.
        print('REVIEW: expired plan endpoint returns',s.client.get('/patients/me/monitoring-plan',headers={'Authorization':'Bearer '+s.pt1}).status_code)
        s.db.execute("UPDATE monitoring_plan SET status='COMPLETED' WHERE plan_id=%s",(s.plan,))
        s.call('GET','/patients/me/monitoring-plan',s.pt1,404)
        require(not s.call('GET','/patients/me/monitoring-schedules',s.pt1),'Completed schedules visible')
        new=s.reading(86,1)
        evaluate_recent_readings(after_reading_id=new-1)
        require(s.count('SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s',(new,))==0,'Completed plan evaluated')
    s.step('P5-08 expiry display and completed-plan evaluator behavior',expiry)

if __name__=='__main__':
    with session() as s:
        phase4(s)
        run(s)
