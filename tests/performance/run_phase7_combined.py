"""Combined Phase 7 candidate validation. Local disposable Docker DB only.
Requires existing query_catalog.py, run_performance_tests.py and
run_rls_occurrence_comparison.py in the same directory. No committed DDL.
"""
import argparse, csv, json, statistics, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
from query_catalog import CASES, CASE_CONTEXT
from run_performance_tests import role_sql, table_metrics
from run_rls_occurrence_comparison import GUARD, CATALOG, BASE, R1

DB = 'vitanex_performance_test'
INDEXES = '''
CREATE INDEX idx_notification_patient_delivered ON public.notification
(recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_notification_clinician_delivered ON public.notification
(recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN ('SENT','READ');
CREATE INDEX idx_alert_rule_plan ON public.alert_rule (plan_id);
CREATE INDEX idx_followup_patient_open ON public.follow_up
(patient_id, due_at DESC, followup_id DESC) WHERE status='OPEN';
'''
POLICY = 'ALTER POLICY sel_scheduled_reading_occurrence ON public.scheduled_reading_occurrence USING ('+R1+');\n'

def decode(s):
    d=json.JSONDecoder(); out=[]
    while s.strip():
        s=s.lstrip(); v,n=d.raw_decode(s); out.append(v); s=s[n:]
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--confirm-local-synthetic',action='store_true',required=True)
    p.add_argument('--reuse-verified-clone',action='store_true',required=True)
    p.add_argument('--container',default='rutgers_postgresql')
    p.add_argument('--source',default='vitanex_latest_test',choices=['vitanex_latest_test','vitanex'])
    p.add_argument('--runs',type=int,default=7,choices=range(3,31))
    p.add_argument('--without-r1',action='store_true',help='Validate indexes alone if security review is pending')
    a=p.parse_args()
    def sql(db,s):
        r=subprocess.run(['docker','exec','-i',a.container,'psql','-X','-q','-A','-t','-v','ON_ERROR_STOP=1','-U','postgres','-d',db],input=s,text=True,encoding='utf-8',capture_output=True)
        if r.returncode: raise RuntimeError(r.stderr)
        return r.stdout.strip()
    def test(s): return sql(DB,s)
    out=Path('performance_results')/('combined_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); out.mkdir(parents=True)
    print('Output:',out,flush=True)
    before=decode(test('BEGIN READ ONLY;'+GUARD+CATALOG+'ROLLBACK;'))[0]
    pol=next(x for x in before['policies'] if x['tablename']=='scheduled_reading_occurrence')
    if ''.join(pol['qual'].split()).replace('public.','')!=BASE: raise RuntimeError('Baseline policy drift')
    source_counts=table_metrics(sql,a.source,out,'source_tables.csv')
    clone_counts=table_metrics(sql,DB,out,'clone_tables.csv')
    if source_counts!=clone_counts: raise RuntimeError('Source/clone row count mismatch')
    catalog_indexes="SELECT COALESCE(json_agg(row_to_json(x) ORDER BY indexname),'[]'::json) FROM (SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public') x;"
    idx_before=decode(test(catalog_indexes))[0]
    if idx_before!=decode(sql(a.source,catalog_indexes))[0]: raise RuntimeError('Source/clone index definitions differ')
    names={x['indexname'] for x in idx_before}
    for name in ('idx_notification_patient_delivered','idx_notification_clinician_delivered','idx_alert_rule_plan','idx_followup_patient_open'):
        if name in names: raise RuntimeError('Candidate index already exists: '+name)
    # Keep the original clinician inbox index: other worker queries may depend on it.
    ddl=INDEXES+('' if a.without_r1 else POLICY)
    (out/'candidate.sql').write_text(ddl,encoding='utf-8')
    size="SELECT json_build_object('index_bytes',sum(pg_indexes_size(relid)), 'table_total_bytes',sum(pg_total_relation_size(relid))) FROM pg_stat_user_tables WHERE schemaname='public';"
    rows=[]; signatures={}; sizes={}
    # Each configuration uses a single transaction, preserving the same data and all indexes.
    # Per-case role resets avoid carrying authorization context between workloads.
    for variant,changes in [('baseline',''),('combined',ddl)]:
        print(variant,flush=True)
        chunks=['BEGIN; SET LOCAL lock_timeout=\'5s\'; SET LOCAL statement_timeout=\'180s\'; SET LOCAL TIME ZONE \'UTC\';',GUARD,changes,size]
        for ident,table,q,existing,variants in CASES:
            q=q.strip().rstrip(';')
            chunks.extend([role_sql(ident),('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q+';\n')*(a.runs+1),"SELECT json_build_object('rows',count(*),'hash_a',COALESCE(sum(hashtextextended(to_jsonb(q)::text,0)::numeric),0),'hash_b',COALESCE(sum(hashtextextended(to_jsonb(q)::text,1)::numeric),0)) FROM ("+q+") q;",'RESET ROLE;'])
        chunks.append('ROLLBACK;')
        data=decode(test('\n'.join(chunks))); sizes[variant]=data.pop(0)
        if len(data)!=len(CASES)*(a.runs+2): raise RuntimeError('Unexpected benchmark output count')
        for k,(ident,table,*_) in enumerate(CASES):
            block=data[k*(a.runs+2):(k+1)*(a.runs+2)]
            plans=[x[0] for x in block[:-1]]; sig=block[-1]; measured=plans[1:]
            if variant=='baseline': signatures[ident]=sig
            equivalent=sig==signatures[ident]
            def nodes(n):
                yield n
                for child in n.get('Plans',[]): yield from nodes(child)
            times=[x['Execution Time'] for x in measured]
            rows.append(dict(test=ident,role=CASE_CONTEXT[ident]['role'],variant=variant,result_equivalent=equivalent,result_rows=sig['rows'],runs=a.runs,median_ms=statistics.median(times),min_ms=min(times),max_ms=max(times),median_shared_hit=statistics.median(x['Plan'].get('Shared Hit Blocks',0) for x in measured),indexes_used='; '.join(sorted({n['Index Name'] for x in measured for n in nodes(x['Plan']) if 'Index Name' in n}))))
            (out/f'{ident}_{variant}.json').write_text(json.dumps(plans,indent=2),encoding='utf-8')
        with (out/'comparison.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    after=decode(test(CATALOG))[0]; idx_after=decode(test(catalog_indexes))[0]
    validation=dict(all_results_equivalent=all(r['result_equivalent'] for r in rows),catalog_unchanged=before==after,index_catalog_unchanged=idx_before==idx_after,storage=sizes,measured_executions=len(rows)*a.runs,rls_candidate=not a.without_r1,empty_baselines=[k for k,v in signatures.items() if not v['rows']])
    (out/'validation.json').write_text(json.dumps(validation,indent=2),encoding='utf-8')
    print(json.dumps(validation,indent=2)); print('Completed:',out)
    if not all(validation[k] for k in ('all_results_equivalent','catalog_unchanged','index_catalog_unchanged')): raise RuntimeError('Validation failed; inspect output')
if __name__=='__main__':
    try: main()
    except Exception as e: print(e,file=sys.stderr); sys.exit(1)
