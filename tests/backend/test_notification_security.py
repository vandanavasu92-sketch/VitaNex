"""Direct database verification using actual restricted API login, not admin role."""
from integration_support import require, session
from phase4_full_integration_test import run as phase4

def run(s):
    from backend.db.connection import get_api_connection
    import psycopg
    def security():
        for role,identity,col in [('patient',s.p1,'recipient_patient_id'),('clinician',s.cid,'recipient_clinician_id')]:
            ids={}
            for state in ('PENDING','SENT','READ','CANCELLED'):
                ids[state]=s.one(f"INSERT INTO notification(patient_id,{col},notification_type,title,message,status,sent_at,read_at) VALUES (%s,%s,'UPCOMING_READING','Security fixture','test',%s,CASE WHEN %s IN ('SENT','READ') THEN now() END,CASE WHEN %s='READ' THEN now() END) RETURNING notification_id",(s.p1,identity,state,state,state))['notification_id']
            def attempt(query,args=(),expected=None,error=False):
                with get_api_connection() as conn:
                    try:
                        with conn.transaction(force_rollback=True):
                            conn.execute('SET LOCAL ROLE vitanex_'+role)
                            conn.execute("SELECT set_config('app.patient_id',%s,true),set_config('app.clinician_id',%s,true)",(str(identity) if role=='patient' else '',str(identity) if role=='clinician' else ''))
                            require(conn.execute("SELECT row_security_active('public.notification') AS active").fetchone()['active'],'RLS disabled')
                            count=conn.execute(query,args).rowcount
                            require(not error,'Forbidden update accepted')
                            if expected is not None: require(count==expected,f'Expected {expected} rows, got {count}')
                    except psycopg.errors.InsufficientPrivilege:
                        if not error: raise
            other_id=s.p2 if role=='patient' else (s.c2 if s.cid==s.c1 else s.c1)
            foreign=s.one(f"INSERT INTO notification(patient_id,{col},notification_type,title,message,status,sent_at) VALUES (%s,%s,'UPCOMING_READING','Foreign security fixture','test','SENT',now()) RETURNING notification_id",(s.p2,other_id))['notification_id']
            attempt('SELECT notification_id FROM notification WHERE notification_id=%s',(foreign,),0)
            attempt("UPDATE notification SET status='READ',read_at=now() WHERE notification_id=%s",(foreign,),0)
            for state in ('PENDING','READ','CANCELLED'):
                attempt("UPDATE notification SET status='READ',read_at=now() WHERE notification_id=%s",(ids[state],),0)
            attempt("UPDATE notification SET status='READ',read_at=now() WHERE notification_id=%s",(ids['SENT'],),1)
            attempt("UPDATE notification SET status='CANCELLED' WHERE notification_id=%s",(ids['SENT'],),error=True)
            attempt("UPDATE notification SET message='forbidden' WHERE notification_id=%s",(ids['SENT'],),error=True)
            attempt('DELETE FROM notification WHERE notification_id=%s',(ids['SENT'],),error=True)
            require(s.one('SELECT status FROM notification WHERE notification_id=%s',(ids['SENT'],))['status']=='SENT','Rollback failed')
    s.step('SEC-01 patient and clinician notification DB transitions, grants and rollback',security)

if __name__=='__main__':
    with session() as s:
        phase4(s)
        run(s)
