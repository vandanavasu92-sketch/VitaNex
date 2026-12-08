"""VitaNex Phase 7 R0-R3 occurrence SELECT policy experiment.
Python stdlib, local Docker psql, existing adherence runner. No COMMIT.
Stop API/workers and disconnect other users from the disposable clone first.
"""
import argparse
import csv
import json
import random
import statistics
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from run_adherence_query_comparison import query, check_catalog, decode_stream

DB = "vitanex_performance_test"
TABLE = "public.scheduled_reading_occurrence"
POLICY = "sel_scheduled_reading_occurrence"
ROLES = ("patient", "clinician")
BASE = "vitanex_can_see_patient(vitanex_owner_scheduled_reading_occurrence(schedule_id))"
OWNER = "public.vitanex_owner_scheduled_reading_occurrence(schedule_id)"
R1 = f"""CASE current_setting('role')
 WHEN 'vitanex_patient' THEN {OWNER} = public.vitanex_patient_identity()
 WHEN 'vitanex_clinician' THEN public.vitanex_is_assigned({OWNER})
 ELSE false END"""
R2 = """CREATE FUNCTION public.perf_rls_occurrence_visible(bigint)
 RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
 SET search_path = pg_catalog, public, pg_temp AS $fn$
 SELECT CASE current_setting('role')
 WHEN 'vitanex_patient' THEN EXISTS (
   SELECT 1 FROM public.monitoring_schedule s
   JOIN public.monitoring_plan p ON p.plan_id=s.plan_id
   WHERE s.schedule_id=$1 AND p.patient_id=public.vitanex_patient_identity())
 WHEN 'vitanex_clinician' THEN EXISTS (
   SELECT 1 FROM public.monitoring_schedule s
   JOIN public.monitoring_plan p ON p.plan_id=s.plan_id
   JOIN public.patient pt ON pt.patient_id=p.patient_id
   WHERE s.schedule_id=$1 AND pt.clinician_id=public.vitanex_clinician_identity())
 ELSE false END
 $fn$;
 REVOKE ALL ON FUNCTION public.perf_rls_occurrence_visible(bigint) FROM PUBLIC;
 GRANT EXECUTE ON FUNCTION public.perf_rls_occurrence_visible(bigint)
 TO vitanex_patient,vitanex_clinician;
"""
# Existing monitoring_schedule RLS already enforces identical ownership.
# No new privileged function is needed for R3.
EXPRESSIONS = {
 "R0": None,
 "R1": R1,
 "R2": "public.perf_rls_occurrence_visible(schedule_id)",
 "R3": "schedule_id IN (SELECT s.schedule_id FROM public.monitoring_schedule s)",
}
CATALOG = """SELECT json_build_object(
 'policies',(SELECT json_agg(row_to_json(p) ORDER BY tablename,policyname)
             FROM pg_policies p WHERE schemaname='public'),
 'functions',(SELECT json_agg(json_build_array(p.oid::regprocedure::text,
   pg_get_functiondef(p.oid),p.proacl::text) ORDER BY p.oid)
 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
 WHERE n.nspname='public' AND p.prokind='f'),
 'rls',(SELECT json_agg(json_build_array(c.relname,c.relrowsecurity,c.relforcerowsecurity)
 ORDER BY c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname='public' AND c.relkind='r'));"""
GUARD = """DO $$ BEGIN
 IF current_database() <> 'vitanex_performance_test' OR NOT
 (SELECT rolsuper FROM pg_roles WHERE rolname=current_user)
 THEN RAISE EXCEPTION 'Wrong database or admin role'; END IF;
 IF (SELECT count(*) FROM pg_roles WHERE rolname IN ('vitanex_patient','vitanex_clinician')
 AND NOT rolsuper AND NOT rolbypassrls)=0 OR
 (SELECT count(*) FROM pg_roles WHERE rolname IN ('vitanex_patient','vitanex_clinician')
 AND NOT rolsuper AND NOT rolbypassrls)<>2
 THEN RAISE EXCEPTION 'Unsafe API roles'; END IF;
 IF (SELECT count(*) FROM pg_policies WHERE schemaname='public'
 AND tablename='scheduled_reading_occurrence')<>1
 THEN RAISE EXCEPTION 'Unexpected occurrence policies'; END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public'
 AND tablename='scheduled_reading_occurrence' AND policyname='sel_scheduled_reading_occurrence'
 AND cmd='SELECT' AND permissive='PERMISSIVE'
 AND roles @> ARRAY['vitanex_patient','vitanex_clinician']::name[]
 AND cardinality(roles)=2)
 THEN RAISE EXCEPTION 'Unexpected occurrence policy'; END IF;
 IF (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
 WHERE n.nspname='public' AND p.proname IN ('vitanex_can_see_patient','vitanex_is_assigned',
 'vitanex_owner_monitoring_schedule','vitanex_owner_scheduled_reading_occurrence')
 AND p.prosecdef AND p.proconfig @> ARRAY['search_path=pg_catalog, public, pg_temp'])<>4
 THEN RAISE EXCEPTION 'Hardening missing'; END IF;
 IF to_regprocedure('public.perf_rls_occurrence_visible(bigint)') IS NOT NULL
 THEN RAISE EXCEPTION 'Unexpected prior benchmark function'; END IF;
 IF (SELECT count(*) FROM public.vital_reading)<1000000
 THEN RAISE EXCEPTION 'Expected large synthetic fixture'; END IF;
END $$;"""
JOIN = """FROM public.scheduled_reading_occurrence o
 JOIN public.monitoring_schedule s ON s.schedule_id=o.schedule_id
 JOIN public.monitoring_plan p ON p.plan_id=s.plan_id
 JOIN public.patient pt ON pt.patient_id=p.patient_id"""
def arr(ids):
    return "ARRAY[" + ",".join(str(int(i)) for i in ids) + "]::bigint[]"

def json_ids(where):
    return f"SELECT COALESCE(json_agg(occurrence_id ORDER BY occurrence_id),'[]'::json) FROM {TABLE} WHERE {where};"

def set_role(role, identity, opposite):
    other = "clinician" if role=="patient" else "patient"
    return f"""SET LOCAL ROLE vitanex_{role};
    SET LOCAL app.{role}_id='{identity}';
    SET LOCAL app.{other}_id='{opposite}';
    DO $$ BEGIN IF current_user <> 'vitanex_{role}' OR NOT row_security_active('{TABLE}'::regclass)
    THEN RAISE EXCEPTION 'RLS not active'; END IF; END $$;"""

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--container",default="rutgers_postgresql")
    p.add_argument("--confirm-local-synthetic", required=True,action="store_true")
    p.add_argument("--reuse-verified-clone", required=True,action="store_true")
    p.add_argument("--runs",type=int,default=7)
    p.add_argument("--patients",type=int,nargs="+",default=[1,2,4])
    p.add_argument("--clinicians",type=int,nargs="+",default=[1,2,3])
    p.add_argument("--output",default="performance_results")
    a=p.parse_args()
    if not 3<=a.runs<=30 or any(i<=0 for i in a.patients+a.clinicians):
        p.error("Use positive IDs and 3-30 runs")
    if min(len(set(a.patients)),len(set(a.clinicians)))<2:
        p.error("At least two distinct identities per role")
    check_catalog()
    def sql(s):
        r=subprocess.run(["docker","exec","-i",a.container,"psql","-X","-q","-A","-t","-v","ON_ERROR_STOP=1","-U","postgres","-d",DB],input=s,text=True,encoding="utf-8",capture_output=True)
        if r.returncode:
            raise RuntimeError(r.stderr)
        return decode_stream(r.stdout)
    out=Path(a.output)/("rls_occurrence_"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    out.mkdir(parents=True)
    print("Output:",out,flush=True)
    before=sql("BEGIN READ ONLY;"+GUARD+CATALOG+"ROLLBACK;")[0]
    def norm(s):
        return "".join(s.split()).replace("public.","")
    pol=next(x for x in before["policies"] if x["tablename"]=="scheduled_reading_occurrence")
    if norm(pol["qual"])!=BASE:
        raise RuntimeError("Baseline policy differs from integrated source")
    sched=[x for x in before["policies"] if x["tablename"]=="monitoring_schedule" and x["cmd"] in ("SELECT","ALL")]
    if len(sched)!=1 or norm(sched[0]["qual"])!="vitanex_can_see_patient(vitanex_owner_monitoring_schedule(plan_id))":
        raise RuntimeError("Unexpected schedule SELECT policy: R3 must be reviewed")
    # Independent owner-derived ground truth, every schedule/status represented.
    samples=sql("BEGIN READ ONLY; SELECT COALESCE(json_agg(row_to_json(x)),'[]'::json) FROM (SELECT min(o.occurrence_id) AS id, p.patient_id AS patient, pt.clinician_id AS clinician "+JOIN+" GROUP BY o.schedule_id,o.status,p.patient_id,pt.clinician_id) x; ROLLBACK;")[0]
    probe_ids=sorted(x["id"] for x in samples)
    if not probe_ids:
        raise RuntimeError("No occurrence probes")
    cases=[]
    for role, ids in (("patient",a.patients),("clinician",a.clinicians)):
        for identity in dict.fromkeys(ids):
            owner=f"{'p.patient_id' if role=='patient' else 'pt.clinician_id'}={identity}"
            owned, schedules=sql("BEGIN READ ONLY; SELECT COALESCE(json_agg(o.occurrence_id ORDER BY o.occurrence_id),'[]'::json) "+JOIN+" WHERE "+owner+"; SELECT COALESCE(json_agg(DISTINCT s.schedule_id),'[]'::json) FROM public.monitoring_schedule s JOIN public.monitoring_plan p USING(plan_id) JOIN public.patient pt ON pt.patient_id=p.patient_id WHERE "+owner+"; ROLLBACK;")
            expected=sorted(x["id"] for x in samples if x[role]==identity)
            if not owned or not expected or len(expected)==len(probe_ids):
                raise RuntimeError(f"Need own AND foreign fixtures: {role}/{identity}")
            cases.append((role,identity,expected,owned,schedules))
    rows=[]; checks=[]; baselines={}
    # Each variant uses its own transaction, with all DDL rolled back.
    # No data writes; same historical date range, quiet clone required.
    for variant, expression in EXPRESSIONS.items():
        print("Testing",variant,flush=True)
        chunks=["BEGIN ISOLATION LEVEL REPEATABLE READ; SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='300s'; SET LOCAL TIME ZONE 'UTC'; SET LOCAL row_security=on; SET LOCAL track_functions='none';",GUARD]
        if variant=="R2":
            chunks.append(R2)
        if expression:
            chunks.append(f"ALTER POLICY {POLICY} ON {TABLE} USING ({expression});")
        for role, identity, expected, owned, schedules in cases:
            chunks.append(set_role(role,identity,""))
            # All owned rows across all statuses and dates plus representative foreign rows.
            chunks.append(json_ids("schedule_id = ANY("+arr(schedules)+")"))
            chunks.append(json_ids("occurrence_id = ANY("+arr(probe_ids)+")"))
            for vital in (None,1):
                q=query(role,identity,vital,"Q0")
                chunks.append("SELECT row_to_json(q) FROM ("+q+") q;")
                chunks.extend(["EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+q+";"]*(a.runs+1))
            chunks.append("RESET ROLE;")
            # Conflicting inactive-role identity must neither expand nor change visible rows.
            chunks.append(set_role(role,identity,1))
            chunks.append(json_ids("occurrence_id = ANY("+arr(probe_ids)+")"))
            chunks.append("RESET ROLE;")
        for role in ROLES:
            for identity in ("", max(a.patients+a.clinicians)+1000000000):
                chunks.append(set_role(role,identity,1))
                chunks.append(json_ids("occurrence_id = ANY("+arr(probe_ids)+")"))
                chunks.append("RESET ROLE;")
        chunks.append("ROLLBACK;")
        objects=iter(sql("\n".join(chunks)))
        for role,identity,expected,owned,schedules in cases:
            actual_owned=next(objects); actual_probe=next(objects)
            passed=actual_owned==owned and actual_probe==expected
            checks.append(dict(variant=variant,role=role,identity=identity,scenario="own_and_foreign",passed=passed,own_rows=len(owned),probe_rows=len(expected)))
            for vital in (None,1):
                result=next(objects)
                plans=[next(objects)[0] for _ in range(a.runs+1)]
                key=(role,identity,vital)
                if variant=="R0":
                    baselines[key]=result
                equal=result==baselines[key]
                times=[x["Execution Time"] for x in plans[1:]]
                rows.append(dict(variant=variant,role=role,identity=identity,vital_type_id=vital,runs=a.runs,result_equivalent=equal,completed=result["completed"],missed=result["missed"],pending_due=result["pending_due"],median_ms=statistics.median(times),min_ms=min(times),max_ms=max(times),median_shared_hit=statistics.median(x["Plan"].get("Shared Hit Blocks",0) for x in plans[1:])))
                (out/f"{variant}_{role}_{identity}_{vital}.json").write_text(json.dumps(plans,indent=2),encoding="utf-8")
            conflict=next(objects)
            checks.append(dict(variant=variant,role=role,identity=identity,scenario="conflicting_inactive_identity",passed=conflict==expected,own_rows=len(owned),probe_rows=len(expected)))
        for role in ROLES:
            for scenario in ("missing_identity","nonexistent_identity"):
                checks.append(dict(variant=variant,role=role,identity="",scenario=scenario,passed=next(objects)==[],own_rows=0,probe_rows=0))
        if next(objects,None) is not None:
            raise RuntimeError("Unexpected SQL result stream")
        after=sql("BEGIN READ ONLY;"+CATALOG+"ROLLBACK;")[0]
        if before!=after:
            raise RuntimeError("Policy/function/RLS catalog differs after rollback")
        for name,data in (("comparison.csv",rows),("isolation.csv",checks)):
            with (out/name).open("w",newline="",encoding="utf-8") as f:
                w=csv.DictWriter(f,fieldnames=list(data[0])); w.writeheader(); w.writerows(data)
        if not all(x["passed"] for x in checks) or not all(x["result_equivalent"] for x in rows):
            raise RuntimeError("Correctness failure; see CSVs. Do not deploy candidate.")
    (out/"validation.json").write_text(json.dumps({"policy_function_rls_catalog_unchanged":True,"all_isolation_checks_passed":True,"all_adherence_results_equivalent":True,"probe_count":len(probe_ids),"measured_executions":len(rows)*a.runs,"scope":"all owned rows, one occurrence per schedule/status for foreign probes; missing, nonexistent and conflicting identity probes"},indent=2),encoding="utf-8")
    print("PASS. Completed:",out)

if __name__=="__main__":
    main()
