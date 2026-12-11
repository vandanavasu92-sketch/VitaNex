"""VitaNex cloud read-only benchmark. Run from tests/performance with psycopg 3.
Standalone eight-query snapshot from final local benchmark catalog. No persistent writes or DDL.
"""
import argparse, csv, hashlib, json, os, re, statistics, time, getpass
from pathlib import Path
from datetime import datetime, timezone
CASES = [('PERF-03',
  'notification',
  '\n'
  '        WITH delivered AS MATERIALIZED (\n'
  '            SELECT notification_id, patient_id, notification_type, priority, title, message,\n'
  '                   status, created_at, sent_at, read_at, followup_id, occurrence_id, alert_id\n'
  '            FROM public.notification\n'
  "            WHERE recipient_patient_id = 1 AND status IN ('SENT', 'READ')\n"
  "              AND (NOT FALSE OR status = 'SENT')\n"
  '            ORDER BY sent_at DESC NULLS LAST, notification_id DESC\n'
  '            LIMIT 100 OFFSET 0\n'
  '        )\n'
  '        SELECT n.notification_id, n.patient_id, n.notification_type, n.priority, n.title, n.message,\n'
  '               n.status, n.created_at, n.sent_at, n.read_at,\n'
  '               f.followup_type, f.due_at AS followup_due,\n'
  '               reading_type.vital_name AS reading_name, o.due_at AS reading_due,\n'
  '               alert_type.vital_name AS alert_vital, a.severity AS alert_severity,\n'
  '               NULL AS patient_name\n'
  '        FROM delivered n\n'
  '        LEFT JOIN public.patient p_patient ON p_patient.patient_id = n.patient_id\n'
  '        LEFT JOIN public.follow_up f ON f.followup_id = n.followup_id AND f.patient_id = n.patient_id\n'
  '        LEFT JOIN public.scheduled_reading_occurrence o ON o.occurrence_id = n.occurrence_id\n'
  '        LEFT JOIN public.monitoring_schedule s ON s.schedule_id = o.schedule_id\n'
  '        LEFT JOIN public.monitoring_plan p ON p.plan_id = s.plan_id AND p.patient_id = n.patient_id\n'
  '        LEFT JOIN public.vital_type reading_type ON reading_type.vital_type_id = s.vital_type_id\n'
  '            AND p.patient_id IS NOT NULL\n'
  '        LEFT JOIN public.alert a ON a.alert_id = n.alert_id AND a.patient_id = n.patient_id\n'
  '        LEFT JOIN public.vital_type alert_type ON alert_type.vital_type_id = a.vital_type_id\n'
  '        ORDER BY n.sent_at DESC NULLS LAST, n.notification_id DESC\n'
  '    ',
  None,
  [('single', '(recipient_patient_id)'),
   ('composite', '(recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC)'),
   ('partial',
    '(recipient_patient_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN '
    "('SENT','READ')")]),
 ('PERF-04',
  'notification',
  '\n'
  '        WITH delivered AS MATERIALIZED (\n'
  '            SELECT notification_id, patient_id, notification_type, priority, title, message,\n'
  '                   status, created_at, sent_at, read_at, followup_id, occurrence_id, alert_id\n'
  '            FROM public.notification\n'
  "            WHERE recipient_clinician_id = 1 AND status IN ('SENT', 'READ')\n"
  "              AND (NOT FALSE OR status = 'SENT')\n"
  '            ORDER BY sent_at DESC NULLS LAST, notification_id DESC\n'
  '            LIMIT 100 OFFSET 0\n'
  '        )\n'
  '        SELECT n.notification_id, n.patient_id, n.notification_type, n.priority, n.title, n.message,\n'
  '               n.status, n.created_at, n.sent_at, n.read_at,\n'
  '               f.followup_type, f.due_at AS followup_due,\n'
  '               reading_type.vital_name AS reading_name, o.due_at AS reading_due,\n'
  '               alert_type.vital_name AS alert_vital, a.severity AS alert_severity,\n'
  "               p_patient.first_name || ' ' || p_patient.last_name AS patient_name\n"
  '        FROM delivered n\n'
  '        LEFT JOIN public.patient p_patient ON p_patient.patient_id = n.patient_id\n'
  '        LEFT JOIN public.follow_up f ON f.followup_id = n.followup_id AND f.patient_id = n.patient_id\n'
  '        LEFT JOIN public.scheduled_reading_occurrence o ON o.occurrence_id = n.occurrence_id\n'
  '        LEFT JOIN public.monitoring_schedule s ON s.schedule_id = o.schedule_id\n'
  '        LEFT JOIN public.monitoring_plan p ON p.plan_id = s.plan_id AND p.patient_id = n.patient_id\n'
  '        LEFT JOIN public.vital_type reading_type ON reading_type.vital_type_id = s.vital_type_id\n'
  '            AND p.patient_id IS NOT NULL\n'
  '        LEFT JOIN public.alert a ON a.alert_id = n.alert_id AND a.patient_id = n.patient_id\n'
  '        LEFT JOIN public.vital_type alert_type ON alert_type.vital_type_id = a.vital_type_id\n'
  '        ORDER BY n.sent_at DESC NULLS LAST, n.notification_id DESC\n'
  '    ',
  'idx_notification_clinician_inbox',
  [('single', '(recipient_clinician_id)'),
   ('composite', '(recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC)'),
   ('partial',
    '(recipient_clinician_id, sent_at DESC NULLS LAST, notification_id DESC) WHERE status IN '
    "('SENT','READ')")]),
 ('PERF-06',
  'scheduled_reading_occurrence',
  '\n'
  'WITH authorized_schedules AS MATERIALIZED (\n'
  '            SELECT s.schedule_id\n'
  '            FROM public.monitoring_plan p\n'
  '\n'
  '            JOIN public.monitoring_schedule s\n'
  '                USING (plan_id)\n'
  '            WHERE p.patient_id = 1\n'
  '        )\n'
  '        SELECT\n'
  '            COALESCE(sum(x.completed), 0)::bigint\n'
  '                AS completed,\n'
  '            COALESCE(sum(x.missed), 0)::bigint\n'
  '                AS missed,\n'
  '            COALESCE(sum(x.pending_due), 0)::bigint\n'
  '                AS pending_due\n'
  '        FROM authorized_schedules a\n'
  '        JOIN public.monitoring_schedule s\n'
  '            USING (schedule_id)\n'
  '        CROSS JOIN LATERAL (\n'
  '            SELECT\n'
  '                count(*) FILTER (\n'
  "                    WHERE o.status = 'COMPLETED'\n"
  '                ) AS completed,\n'
  '                count(*) FILTER (\n'
  "                    WHERE o.status = 'MISSED'\n"
  '                ) AS missed,\n'
  '                count(*) FILTER (\n'
  "                    WHERE o.status = 'PENDING'\n"
  '                ) AS pending_due\n'
  '            FROM public.scheduled_reading_occurrence o\n'
  '            WHERE o.schedule_id = a.schedule_id\n'
  "              AND o.status <> 'CANCELLED'\n"
  "              AND o.due_at >= DATE '2026-09-01'::date\n"
  "              AND o.due_at < (DATE '2026-09-16'::date + 1)\n"
  '              AND o.due_at <= CURRENT_TIMESTAMP\n'
  '        ) x\n'
  '        WHERE TRUE\n'
  '\n',
  'idx_occurrence_schedule_due',
  [('single', '(schedule_id)'),
   ('composite', '(schedule_id, due_at DESC, occurrence_id DESC)'),
   ('partial', "(schedule_id, due_at) WHERE status <> 'CANCELLED'")]),
 ('PERF-07',
  'scheduled_reading_occurrence',
  '\n'
  'WITH authorized_schedules AS MATERIALIZED (\n'
  '                        SELECT\n'
  '                            s.schedule_id,\n'
  '                            s.plan_id,\n'
  '                            s.vital_type_id\n'
  '                        FROM public.monitoring_plan p\n'
  '                        JOIN public.monitoring_schedule s\n'
  '                            USING (plan_id)\n'
  '                        WHERE p.patient_id = 1\n'
  '                    )\n'
  '                    SELECT\n'
  '                        o.occurrence_id,\n'
  '                        o.schedule_id,\n'
  '                        a.plan_id,\n'
  '                        a.vital_type_id,\n'
  '                        vt.vital_name,\n'
  '                        vt.canonical_unit,\n'
  '                        o.due_at,\n'
  '                        o.grace_deadline_at,\n'
  '                        o.status\n'
  '                    FROM authorized_schedules a\n'
  '                    JOIN public.vital_type vt\n'
  '                        USING (vital_type_id)\n'
  '                    CROSS JOIN LATERAL (\n'
  '                        SELECT\n'
  '                            o.occurrence_id,\n'
  '                            o.schedule_id,\n'
  '                            o.due_at,\n'
  '                            o.grace_deadline_at,\n'
  '                            o.status\n'
  '                        FROM public.scheduled_reading_occurrence o\n'
  "                        WHERE o.schedule_id = a.schedule_id AND o.due_at >= DATE '2026-09-01'::date AND "
  "o.due_at < (DATE '2026-09-16'::date + 1)\n"
  '                        ORDER BY\n'
  '                            o.due_at DESC,\n'
  '                            o.occurrence_id DESC\n'
  '                        LIMIT 50\n'
  '                    ) o\n'
  '                    ORDER BY\n'
  '                        o.due_at DESC,\n'
  '                        o.occurrence_id DESC\n'
  '                    LIMIT 50 OFFSET 0\n',
  'idx_occurrence_schedule_due',
  [('single', '(schedule_id)'), ('composite', '(schedule_id, due_at DESC, occurrence_id DESC)')]),
 ('PERF-10',
  'scheduled_reading_occurrence',
  '\n'
  'WITH authorized_schedules AS MATERIALIZED (\n'
  '            SELECT s.schedule_id\n'
  '            FROM public.monitoring_plan p\n'
  '            JOIN public.patient pt ON pt.patient_id = p.patient_id\n'
  '            JOIN public.monitoring_schedule s\n'
  '                USING (plan_id)\n'
  '            WHERE pt.clinician_id = 1\n'
  '        )\n'
  '        SELECT\n'
  '            COALESCE(sum(x.completed), 0)::bigint\n'
  '                AS completed,\n'
  '            COALESCE(sum(x.missed), 0)::bigint\n'
  '                AS missed,\n'
  '            COALESCE(sum(x.pending_due), 0)::bigint\n'
  '                AS pending_due\n'
  '        FROM authorized_schedules a\n'
  '        JOIN public.monitoring_schedule s\n'
  '            USING (schedule_id)\n'
  '        CROSS JOIN LATERAL (\n'
  '            SELECT\n'
  '                count(*) FILTER (\n'
  "                    WHERE o.status = 'COMPLETED'\n"
  '                ) AS completed,\n'
  '                count(*) FILTER (\n'
  "                    WHERE o.status = 'MISSED'\n"
  '                ) AS missed,\n'
  '                count(*) FILTER (\n'
  "                    WHERE o.status = 'PENDING'\n"
  '                ) AS pending_due\n'
  '            FROM public.scheduled_reading_occurrence o\n'
  '            WHERE o.schedule_id = a.schedule_id\n'
  "              AND o.status <> 'CANCELLED'\n"
  "              AND o.due_at >= DATE '2026-09-01'::date\n"
  "              AND o.due_at < (DATE '2026-09-16'::date + 1)\n"
  '              AND o.due_at <= CURRENT_TIMESTAMP\n'
  '        ) x\n'
  '        WHERE TRUE\n'
  '\n',
  'idx_occurrence_schedule_due',
  [('single', '(schedule_id)'), ('composite', '(schedule_id, due_at DESC, occurrence_id DESC)')]),
 ('PERF-11',
  'alert_rule',
  'SELECT\n'
  '                   r.rule_id,\n'
  '                   r.plan_id,\n'
  '                   mp.patient_id,\n'
  "                   p.first_name || ' ' || p.last_name\n"
  '                       AS patient_name,\n'
  '                   mp.plan_name,\n'
  '                   mp.status AS plan_status,\n'
  '                   r.vital_type_id,\n'
  '                   vt.vital_name,\n'
  '                   vt.canonical_unit,\n'
  '                   r.rule_type,\n'
  '                   r.measured_component,\n'
  '                   r.context_type,\n'
  '                   r.context_value,\n'
  '                   r.low_limit,\n'
  '                   r.high_limit,\n'
  '                   r.rule_parameters,\n'
  '                   r.severity,\n'
  '                   r.evaluation_window,\n'
  '                   r.escalation_delay_minutes,\n'
  '                   r.enabled,\n'
  '                   r.created_at\n'
  '               FROM public.alert_rule r\n'
  '               JOIN public.monitoring_plan mp\n'
  '                   ON mp.plan_id = r.plan_id\n'
  '               JOIN public.patient p\n'
  '                   ON p.patient_id = mp.patient_id\n'
  '               JOIN public.vital_type vt\n'
  '                   ON vt.vital_type_id = r.vital_type_id\n'
  '               WHERE p.clinician_id = 1\n'
  '                 AND (NULL::bigint IS NULL\n'
  '                      OR mp.patient_id = NULL)\n'
  '                 AND (NULL::bigint IS NULL\n'
  '                      OR r.plan_id = NULL)\n'
  '                 AND (NULL::smallint IS NULL\n'
  '                      OR r.vital_type_id = NULL)\n'
  '                 AND (NULL::text IS NULL\n'
  '                      OR r.rule_type = NULL)\n'
  '                 AND (NULL::text IS NULL\n'
  '                      OR r.severity = NULL)\n'
  '                 AND (NULL::boolean IS NULL\n'
  '                      OR r.enabled = NULL)\n'
  '               ORDER BY\n'
  '                   mp.patient_id ASC,\n'
  '                   r.vital_type_id ASC,\n'
  '                   r.rule_id ASC\n'
  '               LIMIT 100 OFFSET 0',
  None,
  [('single', '(plan_id)'), ('composite', '(plan_id, vital_type_id, rule_id)')]),
 ('PERF-12',
  'alert_rule',
  'SELECT\n'
  '                   r.rule_id,\n'
  '                   r.plan_id,\n'
  '                   mp.patient_id,\n'
  "                   p.first_name || ' ' || p.last_name\n"
  '                       AS patient_name,\n'
  '                   mp.plan_name,\n'
  '                   mp.status AS plan_status,\n'
  '                   r.vital_type_id,\n'
  '                   vt.vital_name,\n'
  '                   vt.canonical_unit,\n'
  '                   r.rule_type,\n'
  '                   r.measured_component,\n'
  '                   r.context_type,\n'
  '                   r.context_value,\n'
  '                   r.low_limit,\n'
  '                   r.high_limit,\n'
  '                   r.rule_parameters,\n'
  '                   r.severity,\n'
  '                   r.evaluation_window,\n'
  '                   r.escalation_delay_minutes,\n'
  '                   r.enabled,\n'
  '                   r.created_at\n'
  '               FROM public.alert_rule r\n'
  '               JOIN public.monitoring_plan mp\n'
  '                   ON mp.plan_id = r.plan_id\n'
  '               JOIN public.patient p\n'
  '                   ON p.patient_id = mp.patient_id\n'
  '               JOIN public.vital_type vt\n'
  '                   ON vt.vital_type_id = r.vital_type_id\n'
  '               WHERE p.clinician_id = 1\n'
  '                 AND (1::bigint IS NULL\n'
  '                      OR mp.patient_id = 1)\n'
  '                 AND (NULL::bigint IS NULL\n'
  '                      OR r.plan_id = NULL)\n'
  '                 AND (1::smallint IS NULL\n'
  '                      OR r.vital_type_id = 1)\n'
  '                 AND (NULL::text IS NULL\n'
  '                      OR r.rule_type = NULL)\n'
  '                 AND (NULL::text IS NULL\n'
  '                      OR r.severity = NULL)\n'
  '                 AND (TRUE::boolean IS NULL\n'
  '                      OR r.enabled = TRUE)\n'
  '               ORDER BY\n'
  '                   mp.patient_id ASC,\n'
  '                   r.vital_type_id ASC,\n'
  '                   r.rule_id ASC\n'
  '               LIMIT 100 OFFSET 0',
  None,
  [('single', '(plan_id)'), ('composite', '(plan_id, vital_type_id, rule_id)')]),
 ('PERF-17',
  'follow_up',
  'SELECT\n'
  '                   f.followup_id,\n'
  '                   f.followup_type,\n'
  '                   f.description,\n'
  '                   f.assigned_at,\n'
  '                   f.due_at,\n'
  '                   f.status,\n'
  '                   f.completed_at,\n'
  '                   (\n'
  "                       f.status = 'OPEN'\n"
  '                       AND f.due_at < CURRENT_TIMESTAMP\n'
  '                   ) AS is_overdue\n'
  '               FROM public.follow_up f\n'
  '               WHERE f.patient_id = 4\n'
  '                 AND (\n'
  "                     'OPEN'::text IS NULL\n"
  "                     OR f.status = 'OPEN'\n"
  '                 )\n'
  '                 AND (\n'
  '                     NOT TRUE\n'
  '                     OR (\n'
  "                         f.status = 'OPEN'\n"
  '                         AND f.due_at < CURRENT_TIMESTAMP\n'
  '                     )\n'
  '                 )\n'
  '               ORDER BY f.due_at DESC, f.followup_id DESC\n'
  '               LIMIT 100 OFFSET 0',
  None,
  [('single', '(patient_id)'),
   ('composite', '(patient_id, due_at DESC, followup_id DESC)'),
   ('partial', "(patient_id, due_at DESC, followup_id DESC) WHERE status='OPEN'")])]
CASE_CONTEXT = {'PERF-03': {'identity': 1,
             'role': 'patient',
             'source': 'backend/api/clinical_workflows.py::patient_notifications'},
 'PERF-04': {'identity': 1,
             'role': 'clinician',
             'source': 'backend/api/clinical_workflows.py::list_notifications '
                       '(clinician)'},
 'PERF-06': {'identity': 1,
             'role': 'patient',
             'source': 'backend/services/monitoring_adherence.py::calculate_monitoring_adherence '
                       '(patient)'},
 'PERF-07': {'identity': 1,
             'role': 'patient',
             'source': 'backend/api/monitoring.py::fetch_monitoring_occurrences'},
 'PERF-10': {'identity': 1,
             'role': 'clinician',
             'source': 'backend/services/monitoring_adherence.py::calculate_monitoring_adherence '
                       '(clinician)'},
 'PERF-11': {'identity': 1,
             'role': 'clinician',
             'source': 'backend/api/clinical_workflows.py::list_alert_rules'},
 'PERF-12': {'identity': 1,
             'role': 'clinician',
             'source': 'backend/api/clinical_workflows.py::list_alert_rules'},
 'PERF-17': {'identity': 4,
             'role': 'patient',
             'source': 'backend/api/clinical_workflows.py::patient_follow_ups'}}

DEFAULT = ['PERF-03','PERF-04','PERF-06','PERF-07','PERF-10','PERF-11','PERF-12','PERF-17']
INDEXES = {'idx_notification_patient_delivered','idx_notification_clinician_delivered','idx_alert_rule_plan','idx_followup_patient_open'}

def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str), encoding='utf-8')

def csv_save(path, rows):
    if rows:
        with path.open('w', newline='', encoding='utf-8') as f:
            w=csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--confirm-neon-read-only',action='store_true',required=True)
    p.add_argument('--benchmark-host', required=True, help='Exact direct hostname of the existing Neon database')
    p.add_argument('--stage',choices=['inspect','current'],default='current')
    p.add_argument('--runs',type=int,default=7)
    p.set_defaults(cases=DEFAULT)
    p.add_argument('--patient-id',type=int,default=274)
    p.add_argument('--clinician-id',type=int,default=34)
    a=p.parse_args()
    if not 3<=a.runs<=10 or min(a.patient_id,a.clinician_id)<1: p.error('Invalid runs or identities')
    import psycopg
    from psycopg import sql
    host=a.benchmark_host.strip().lower()
    if not re.fullmatch(r'ep-[a-z0-9-]+(?:\.[a-z0-9-]+)+\.neon\.tech',host) or '-pooler' in host:
        p.error('Provide an exact direct Neon hostname (not a pooler)')
    if os.getenv('DB_HOST')!=host or os.getenv('DB_NAME')!='vitanex' or os.getenv('DB_API_USER')!='vitanex_api' or os.getenv('DB_PORT','5432')!='5432':
        p.error('Set the approved direct Neon host, database, API user and port in the terminal; no .env is loaded')
    if os.getenv('PGSSLMODE')!='verify-full' or os.getenv('PGCHANNELBINDING')!='require' or not os.getenv('PGSSLROOTCERT'):
        p.error('Configure verify-full, trusted CA and required channel binding first')
    password=os.getenv('DB_API_PASSWORD') or getpass.getpass('Neon API password: ')
    out=Path('performance_results')/('neon_'+a.stage+'_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); out.mkdir(parents=True)
    rows=[]; meta={'stage':a.stage,'completed':False,'patient_id':a.patient_id,'clinician_id':a.clinician_id,'runs':a.runs,'cases':a.cases,'target_host':host,'database':os.environ['DB_NAME'],'api_user':os.environ['DB_API_USER']}
    save(out/'validation.json',meta)
    print('Benchmark target:',host,flush=True)
    print('READ ONLY: no data, index, policy or trigger changes.',flush=True)
    start=time.perf_counter()
    with psycopg.connect(host=host,port=5432,dbname='vitanex',user='vitanex_api',password=password,sslmode='verify-full',sslrootcert=os.environ['PGSSLROOTCERT'],channel_binding='require',connect_timeout=15,autocommit=True,options='-c default_transaction_read_only=on') as conn:
        meta['connection_ms']=round((time.perf_counter()-start)*1000,3)
        def begin():
            conn.execute('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY'); conn.execute("SET LOCAL statement_timeout='30s'"); conn.execute("SET LOCAL lock_timeout='3s'"); conn.execute("SET LOCAL TIME ZONE 'UTC'"); conn.execute('SET LOCAL search_path=pg_catalog,public,pg_temp')
            if conn.execute('SHOW transaction_read_only').fetchone()[0]!='on': raise RuntimeError('Read-only transaction required')
        def role(r,i):
            conn.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier('vitanex_'+r)))
            for k in ('patient','clinician'):
                conn.execute('SELECT set_config(%s,%s,true)',('app.'+k+'_id',str(i) if k==r else ''))
            if conn.execute('SELECT current_user').fetchone()[0]!='vitanex_'+r: raise RuntimeError('Wrong role')
        begin()
        try:
            meta['server']=list(conn.execute('SELECT current_database(), current_user, version()').fetchone())
            ix=dict(conn.execute("SELECT indexname,indexdef FROM pg_indexes WHERE schemaname='public' AND indexname=ANY(%s)",(list(INDEXES),)).fetchall())
            policy=conn.execute("SELECT qual FROM pg_policies WHERE schemaname='public' AND tablename='scheduled_reading_occurrence' AND policyname='sel_scheduled_reading_occurrence'").fetchone()
            if not policy: raise RuntimeError('Expected occurrence policy missing')
            qual=policy[0] or ''; r1=all(x in qual for x in ('CASE','vitanex_patient_identity','vitanex_is_assigned','vitanex_owner_scheduled_reading_occurrence')) and 'vitanex_can_see_patient' not in qual
            old='vitanex_can_see_patient' in qual and 'vitanex_owner_scheduled_reading_occurrence' in qual
            state='optimized' if set(ix)==INDEXES and r1 else 'baseline' if not ix and old else 'mixed_or_unknown'
            meta.update(schema_state=state,indexes=ix,occurrence_policy=qual)
            print('Detected schema:',state,flush=True); save(out/'validation.json',meta)
            # Record actual schema state; never change it.
            tables=conn.execute("SELECT relname,n_live_tup,pg_table_size(relid),pg_indexes_size(relid),pg_total_relation_size(relid) FROM pg_stat_user_tables WHERE schemaname='public' ORDER BY relname").fetchall()
            csv_save(out/'tables.csv',[dict(table=t,estimated_rows=n,table_bytes=b,index_bytes=i,total_bytes=z) for t,n,b,i,z in tables])
        finally: conn.execute('ROLLBACK')
        if a.stage=='inspect':
            meta['completed']=True; save(out/'validation.json',meta); print(out); return
        # Confirm assigned demo patient under clinician RLS, and patient identity under patient RLS.
        for r,i in [('patient',a.patient_id),('clinician',a.clinician_id)]:
            begin()
            try:
                role(r,i)
                if not conn.execute("SELECT row_security_active('public.patient'::regclass)").fetchone()[0]: raise RuntimeError('Patient RLS inactive')
                if not conn.execute('SELECT EXISTS(SELECT 1 FROM public.patient WHERE patient_id=%s AND clinician_id=%s)',(a.patient_id,a.clinician_id)).fetchone()[0]: raise RuntimeError('Demo assignment not visible')
                if r=='patient' and conn.execute('SELECT EXISTS(SELECT 1 FROM public.patient WHERE patient_id<>%s)',(a.patient_id,)).fetchone()[0]: raise RuntimeError('Foreign patient visible')
                if r=='clinician' and conn.execute('SELECT EXISTS(SELECT 1 FROM public.patient WHERE clinician_id IS DISTINCT FROM %s)',(i,)).fetchone()[0]: raise RuntimeError('Foreign clinician patient visible')
            finally: conn.execute('ROLLBACK')
        for ident,table,q,*_ in CASES:
            if ident not in a.cases: continue
            ctx=CASE_CONTEXT[ident]; r=ctx['role']; i=a.patient_id if r=='patient' else a.clinician_id
            # Explicit fixture substitutions only, preserving query shape and historical window.
            q=re.sub(r'(\b(?:recipient_patient_id|patient_id)\s*=\s*)(?:1|4)\b',lambda m:m[1]+str(a.patient_id),q)
            q=re.sub(r'(\b(?:recipient_clinician_id|clinician_id)\s*=\s*)1\b',lambda m:m[1]+str(a.clinician_id),q)
            if ident=='PERF-12': q=q.replace('(1::bigint IS NULL','('+str(a.patient_id)+'::bigint IS NULL')
            q=q.strip().rstrip(';')
            if r not in ('patient','clinician') or not re.match(r'^(SELECT|WITH)\b',q,re.I) or ';' in q: raise RuntimeError('Unexpected query shape')
            digest=hashlib.sha256(q.encode()).hexdigest()
            meta.setdefault('query_hashes',{})[ident]=digest
            begin()
            try:
                role(r,i)
                if not conn.execute('SELECT row_security_active(%s::regclass)',('public.'+table,)).fetchone()[0]: raise RuntimeError('RLS inactive: '+ident)
                plans=[]; wall=[]
                for j in range(a.runs+1):
                    t=time.perf_counter(); plan=conn.execute('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+q).fetchone()[0][0]; elapsed=(time.perf_counter()-t)*1000
                    if j: plans.append(plan); wall.append(elapsed)
                signature=conn.execute("SELECT count(*),coalesce(sum(hashtextextended(to_jsonb(q)::text,0)::numeric),0),coalesce(sum(hashtextextended(to_jsonb(q)::text,1)::numeric),0) FROM ("+q+") q").fetchone()
                times=[x['Execution Time'] for x in plans]
                rows.append(dict(test=ident,role=r,identity=i,result_rows=signature[0],result_digest=f'{signature[1]}:{signature[2]}',median_ms=statistics.median(times),min_ms=min(times),max_ms=max(times),median_explain_roundtrip_ms=statistics.median(wall),median_planning_ms=statistics.median(x['Planning Time'] for x in plans),median_shared_hit=statistics.median(x['Plan'].get('Shared Hit Blocks',0) for x in plans),median_shared_read=statistics.median(x['Plan'].get('Shared Read Blocks',0) for x in plans)))
                save(out/(ident+'_plans.json'),plans); csv_save(out/'measurements.csv',rows)
                print(ident, 'rows=',signature[0], 'median ms=',round(statistics.median(times),3),flush=True)
                if not signature[0]: print('WARNING: empty result; limited performance evidence',flush=True)
            finally: conn.execute('ROLLBACK')
        if set(r['test'] for r in rows)!=set(a.cases): raise RuntimeError('Missing benchmark cases')
        meta['measured_executions']=len(rows)*a.runs; meta['completed']=True; meta['limitations']='Estimated table counts; schema detection is structural, not exact DDL certification; limited patient-table isolation probes; no worker queries or API timing; live data may change.'
        save(out/'validation.json',meta); print('Completed:',out)

if __name__=='__main__': main()
