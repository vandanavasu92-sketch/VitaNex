"""Isolated notification sensitivity benchmark; run only on synthetic clone."""
import argparse
import csv
import json
from pathlib import Path
from benchmark_extra import sql, decode, summary

DISTRIBUTIONS = [(100,0,0,0),(80,15,5,0),(34,33,33,0),(10,80,10,0),
                 (20,20,60,0),(5,5,90,0),(0,0,100,0),(10,20,60,10)]
RECIPIENTS = ('recipient_patient_id','recipient_clinician_id')
VARIANTS = ('heap','single','composite','partial')

def setup(dist):
    p,s,r,c = dist
    return f"""CREATE TEMP TABLE perf_notice AS
    WITH ranked AS (SELECT n.*, ntile(100) OVER
      (ORDER BY md5(notification_id::text), notification_id) AS bucket
      FROM public.notification n)
    SELECT * FROM ranked;
    UPDATE perf_notice SET status=CASE WHEN bucket<={p} THEN 'PENDING'
      WHEN bucket<={p+s} THEN 'SENT' WHEN bucket<={p+s+r} THEN 'READ'
      ELSE 'CANCELLED' END,
      sent_at=CASE WHEN bucket>{p} AND bucket<={p+s+r}
        THEN created_at+interval '1 minute' END,
      read_at=CASE WHEN bucket>{p+s} AND bucket<={p+s+r}
        THEN created_at+interval '6 minutes' END;
    ALTER TABLE perf_notice DROP COLUMN bucket;
    CREATE TEMP TABLE perf_notice_clean AS SELECT * FROM perf_notice;
    DROP TABLE perf_notice;
    ALTER TABLE perf_notice_clean RENAME TO perf_notice;
    """

def ddl(recipient, variant):
    if variant=='heap': return ''
    keys=recipient if variant=='single' else f'{recipient}, sent_at DESC NULLS LAST, notification_id DESC'
    pred=" WHERE status IN ('SENT','READ')" if variant=='partial' else ''
    return f'CREATE INDEX perf_candidate ON perf_notice ({keys}){pred};'

def run(a, prep, statements):
    return decode(sql(a.container, "BEGIN; SET LOCAL statement_timeout='180s'; SET LOCAL lock_timeout='5s';\n"+prep+'\n'+statements+'\nROLLBACK;'))

def recipients(a, col):
    raw=sql(a.container,f"SELECT json_agg(x ORDER BY n,id) FROM (SELECT {col} id,count(*) n FROM public.notification WHERE {col} IS NOT NULL GROUP BY {col}) x;")
    x=json.loads(raw)
    if len(x)<3: raise RuntimeError('Need three recipients')
    distinct = {}
    for item in x:
        distinct.setdefault(item['n'], item)
    values = list(distinct.values())
    if len(values) < 3:
        raise RuntimeError('Need three distinct recipient volumes')
    return list(zip(('low','medium','high'),
                    (values[0], values[len(values)//2], values[-1])))

def csvout(path, rows):
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def read_tests(a,out):
    rows=[]; evidence=[]
    for col in RECIPIENTS:
        identities=recipients(a,col)
        for d,dist in enumerate(DISTRIBUTIONS,1):
            baseline={}
            for variant in VARIANTS:
                prep=setup(dist)+ddl(col,variant)+' ANALYZE perf_notice;'
                for volume,identity in identities:
                    ident=int(identity['id'])
                    q=f"SELECT * FROM perf_notice WHERE {col}={ident} AND status IN ('SENT','READ') ORDER BY sent_at DESC NULLS LAST, notification_id DESC LIMIT 100"
                    meta=f"SELECT json_build_object('ids',COALESCE((SELECT json_agg(notification_id ORDER BY sent_at DESC NULLS LAST,notification_id DESC) FROM ({q}) z),'[]'::json),'bytes',COALESCE(pg_relation_size(to_regclass('pg_temp.perf_candidate')),0),'indexes',(SELECT COALESCE(json_agg(indexname),'[]'::json) FROM pg_indexes WHERE schemaname=(SELECT nspname FROM pg_namespace WHERE oid=pg_my_temp_schema()) AND tablename='perf_notice'),'planner',json_build_object('enable_indexscan',current_setting('enable_indexscan'),'enable_bitmapscan',current_setting('enable_bitmapscan'),'enable_seqscan',current_setting('enable_seqscan'),'random_page_cost',current_setting('random_page_cost')),'distribution',(SELECT json_object_agg(status,n) FROM (SELECT status,count(*) n FROM perf_notice GROUP BY status) s));"
                    result=run(a,prep,meta+('\nEXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q+';')*(a.runs+1))
                    m=result[0]; plans=[x[0] for x in result[2:]]
                    if len(plans)!=a.runs or (('perf_candidate' in m['indexes']) != (variant!='heap')):
                        raise RuntimeError('Missing plans or unexpected index inventory')
                    total=sum(m['distribution'].values())
                    if total != 12600 or any(m['distribution'].get(k,0)*100 != total*v for k,v in zip(('PENDING','SENT','READ','CANCELLED'),dist)):
                        raise RuntimeError('Unexpected fixture distribution')
                    if variant=='heap': baseline[ident]=m['ids']
                    if m['ids']!=baseline[ident] or any(p['Plan']['Actual Rows']!=len(m['ids']) for p in plans): raise RuntimeError('Result mismatch')
                    row=dict(distribution=f'D{d}',recipient=col,volume=volume,identity=ident,total_recipient_rows=identity['n'],variant=variant,rows=len(m['ids']),index_bytes=m['bytes'],actual_distribution=json.dumps(m['distribution'],sort_keys=True),**summary([p['Execution Time'] for p in plans]))
                    rows.append(row); evidence.append(dict(case=row,plans=plans,metadata=m))
                print(f'D{d} {col} {variant}',flush=True)
    csvout(out/'notification_sensitivity_read.csv',rows)
    (out/'notification_sensitivity_plans.json').write_text(json.dumps(evidence),encoding='utf-8')

def write_tests(a,out):
    rows=[]; evidence=[]
    # D5 is the representative write fixture; transitions use identical rows per variant.
    for col in RECIPIENTS:
        for variant in VARIANTS:
            for op in ('insert','pending_to_sent','sent_to_read'):
                timings=[]; ps=[]
                for i in range(a.runs+1):
                    prep=setup(DISTRIBUTIONS[4])+ddl(col,variant)
                    if op=='insert':
                        prep+=' CREATE TEMP TABLE perf_batch AS SELECT * FROM perf_notice ORDER BY notification_id LIMIT 1000; DELETE FROM perf_notice WHERE notification_id IN (SELECT notification_id FROM perf_batch);'
                        q='INSERT INTO perf_notice SELECT * FROM perf_batch'
                    else:
                        status='PENDING' if op=='pending_to_sent' else 'SENT'
                        prep+=f" CREATE TEMP TABLE perf_batch AS SELECT notification_id FROM perf_notice WHERE status='{status}' ORDER BY notification_id LIMIT 1000;"
                        change="status='SENT', sent_at=created_at+interval '1 minute', read_at=NULL" if op=='pending_to_sent' else "status='READ', read_at=sent_at+interval '5 minutes'"
                        q=f'UPDATE perf_notice SET {change} WHERE notification_id IN (SELECT notification_id FROM perf_batch)'
                    prep+=' ANALYZE perf_notice;'
                    if op=='insert':
                        check = "SELECT count(*) FROM perf_notice n JOIN perf_batch b USING(notification_id) WHERE to_jsonb(n)=to_jsonb(b)"
                    else:
                        target = 'SENT' if op=='pending_to_sent' else 'READ'
                        valid = "n.sent_at=n.created_at+interval '1 minute' AND n.read_at IS NULL" if target=='SENT' else "n.read_at=n.sent_at+interval '5 minutes'"
                        check = f"SELECT count(*) FROM perf_notice n JOIN perf_batch b USING(notification_id) WHERE n.status='{target}' AND {valid}"
                    result=run(a,prep,"SELECT json_build_object('batch',(SELECT count(*) FROM perf_batch),'before',(SELECT count(*) FROM perf_notice)); EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+q+"; SELECT json_build_object('matched',("+check+"),'after',(SELECT count(*) FROM perf_notice));")
                    if result[2]['matched']!=1000 or result[2]['after']!=result[0]['before']+(1000 if op=='insert' else 0):
                        raise RuntimeError('Write result validation failed')
                    if result[0]['batch']!=1000: raise RuntimeError('Unexpected batch size')
                    p=result[1][0]; timings.append(p['Execution Time']); ps.append(p)
                row=dict(distribution='D5',recipient=col,variant=variant,operation=op,batch_rows=1000,**summary(timings[1:])); rows.append(row); evidence.append(dict(case=row,plans=ps[1:])); print(col,variant,op,flush=True)
    csvout(out/'notification_sensitivity_write.csv',rows)
    (out/'notification_sensitivity_write_plans.json').write_text(json.dumps(evidence),encoding='utf-8')

def main():
    p=argparse.ArgumentParser(); p.add_argument('--confirm-local-synthetic',action='store_true',required=True); p.add_argument('--container',default='rutgers_postgresql'); p.add_argument('--runs',type=int,default=7); p.add_argument('--output',required=True); p.add_argument('--mode',choices=('read','write'),required=True); a=p.parse_args()
    if a.runs<3: p.error('At least three runs required')
    out=Path(a.output); out.mkdir(parents=True,exist_ok=True)
    (read_tests if a.mode=='read' else write_tests)(a,out)
if __name__=='__main__': main()
