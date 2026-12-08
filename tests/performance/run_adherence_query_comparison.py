"""VitaNex Phase 7: read-only adherence query comparisons (PERF-06/10).

Save beside run_performance_tests.py and query_catalog.py.
Python 3.10+, local Docker PostgreSQL 14+. Synthetic data only.
No index, schema, RLS, data or statistics changes. No credentials stored.
"""
import argparse
import csv
import json
import math
import random
import re
import statistics
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from query_catalog import CASES, CASE_CONTEXT
from run_performance_tests import DB, table_metrics

VARIANTS = ("Q0", "Q1", "Q2", "Q3", "Q4")
TABLE = "scheduled_reading_occurrence"
COUNTS = ("completed", "missed", "pending_due")
START, END = "2026-09-01", "2026-09-16"


def normalize(sql):
    return re.sub(r"\s*([()])\s*", r"\1", " ".join(sql.split()).rstrip(";"))


def query(role, identity, vital, variant, start=START, end=END):
    """Only controlled literals from validated args/fixture metadata are used."""
    if role not in ("patient", "clinician") or variant not in VARIANTS:
        raise ValueError("Invalid role/variant")
    identity = int(identity)
    vital = None if vital is None else int(vital)
    start, end = date.fromisoformat(start).isoformat(), date.fromisoformat(end).isoformat()
    remove_join = variant in ("Q1", "Q4")
    set_based = variant in ("Q2", "Q4")
    stage_plans = variant in ("Q3", "Q4")
    patient_join = ("JOIN public.patient pt ON pt.patient_id = p.patient_id"
                    if role == "clinician" else "")
    scope = f"{'pt.clinician_id' if role == 'clinician' else 'p.patient_id'} = {identity}"
    inner_filter = f"AND s.vital_type_id = {vital}" if remove_join and vital is not None else ""
    outer_filter = f"AND s.vital_type_id = {vital}" if not remove_join and vital is not None else ""

    if stage_plans:
        cte = f"""WITH authorized_plans AS MATERIALIZED (
            SELECT p.plan_id
            FROM public.monitoring_plan p
            {patient_join}
            WHERE {scope}
        ), authorized_schedules AS MATERIALIZED (
            SELECT s.schedule_id
            FROM authorized_plans p
            JOIN public.monitoring_schedule s USING (plan_id)
            WHERE TRUE {inner_filter}
        )"""
    else:
        cte = f"""WITH authorized_schedules AS MATERIALIZED (
            SELECT s.schedule_id
            FROM public.monitoring_plan p
            {patient_join}
            JOIN public.monitoring_schedule s
                USING (plan_id)
            WHERE {scope}
            {inner_filter}
        )"""

    schedule_join = "" if remove_join else "JOIN public.monitoring_schedule s USING (schedule_id)"
    filters = f"""o.status <> 'CANCELLED'
              AND o.due_at >= DATE '{start}'::date
              AND o.due_at < (DATE '{end}'::date + 1)
              AND o.due_at <= CURRENT_TIMESTAMP"""

    if set_based:
        return f"""{cte}
        SELECT
            count(*) FILTER (WHERE o.status = 'COMPLETED') AS completed,
            count(*) FILTER (WHERE o.status = 'MISSED') AS missed,
            count(*) FILTER (WHERE o.status = 'PENDING') AS pending_due
        FROM authorized_schedules a
        {schedule_join}
        JOIN public.scheduled_reading_occurrence o
            ON o.schedule_id = a.schedule_id
        WHERE {filters}
        {outer_filter}"""

    return f"""{cte}
        SELECT
            COALESCE(sum(x.completed), 0)::bigint AS completed,
            COALESCE(sum(x.missed), 0)::bigint AS missed,
            COALESCE(sum(x.pending_due), 0)::bigint AS pending_due
        FROM authorized_schedules a
        {schedule_join}
        CROSS JOIN LATERAL (
            SELECT
                count(*) FILTER (WHERE o.status = 'COMPLETED') AS completed,
                count(*) FILTER (WHERE o.status = 'MISSED') AS missed,
                count(*) FILTER (WHERE o.status = 'PENDING') AS pending_due
            FROM public.scheduled_reading_occurrence o
            WHERE o.schedule_id = a.schedule_id
              AND {filters}
        ) x
        WHERE TRUE
        {outer_filter}"""


def check_catalog():
    """Fail closed if the integrated catalog baseline has drifted."""
    identities = {}
    for case_id, role in (("PERF-06", "patient"), ("PERF-10", "clinician")):
        ctx = CASE_CONTEXT[case_id]
        entry = next(c for c in CASES if c[0] == case_id)
        if ctx["role"] != role or entry[1] != TABLE:
            raise RuntimeError(f"Unexpected catalog context: {case_id}")
        identity = int(ctx["identity"])
        if identity <= 0:
            raise RuntimeError("Expected a positive synthetic fixture identity")
        if normalize(query(role, identity, None, "Q0")) != normalize(entry[2]):
            raise RuntimeError(f"Q0 differs from {case_id} in query_catalog.py; review source.")
        identities[role] = identity
    return identities


def decode_stream(raw):
    decoder = json.JSONDecoder()
    objects = []
    while raw.strip():
        raw = raw.lstrip()
        obj, end = decoder.raw_decode(raw)
        objects.append(obj)
        raw = raw[end:]
    return objects


def nodes(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from nodes(child)


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def write_csv(path, rows):
    if rows:
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def counts_sql(sql):
    return "SELECT row_to_json(q) FROM (" + sql + ") q;\n"


def validate_counts(value):
    if (not isinstance(value, dict) or set(value) != set(COUNTS)
            or any(type(value[k]) is not int or value[k] < 0 for k in COUNTS)):
        raise RuntimeError(f"Unexpected adherence result: {value!r}")
    return value


def role_setup(role, identity, timeout):
    other = "clinician" if role == "patient" else "patient"
    tables = [TABLE, "monitoring_plan", "monitoring_schedule"]
    if role == "clinician":
        tables.append("patient")
    rls_columns = ", ".join(
        f"'{table}', row_security_active('public.{table}'::regclass)" for table in tables
    )
    return f"""BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
    SET LOCAL lock_timeout = '5s';
    SET LOCAL statement_timeout = '{timeout}s';
    SET LOCAL ROLE vitanex_{role};
    SET LOCAL TIME ZONE 'UTC';
    SET LOCAL row_security = on;
    SET LOCAL app.{role}_id = '{identity}';
    SET LOCAL app.{other}_id = '';
    DO $$ BEGIN
        IF current_database() <> '{DB}'
           OR current_user <> 'vitanex_{role}'
           OR NOT row_security_active('public.{TABLE}'::regclass)
        THEN RAISE EXCEPTION 'Unexpected database, role or inactive occurrence RLS';
        END IF;
    END $$;
    SELECT json_build_object('database', current_database(),
        'role', current_user, 'as_of', CURRENT_TIMESTAMP,
        'rls', json_build_object({rls_columns}));
    """


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--container", default="rutgers_postgresql")
    p.add_argument("--source", default="vitanex_latest_test")
    p.add_argument("--confirm-local-synthetic", action="store_true", required=True)
    p.add_argument("--reuse-verified-clone", action="store_true", required=True)
    p.add_argument("--runs", type=int, default=7)
    p.add_argument("--vital-type-id", type=int, default=1)
    p.add_argument("--timeout-seconds", type=int, default=180)
    p.add_argument("--output", default="performance_results")
    p.add_argument("--roles", nargs="+", choices=("patient", "clinician"),
                   default=["clinician", "patient"])
    args = p.parse_args()
    if not re.fullmatch(r"vitanex(?:_[A-Za-z0-9_]+)?", args.source) or args.source == DB:
        p.error("Source must be a separate local VitaNex database")
    if not 3 <= args.runs <= 30 or not 1 <= args.vital_type_id <= 32767:
        p.error("Use 3–30 runs and a positive smallint vital-type ID")
    if not 1 <= args.timeout_seconds <= 600:
        p.error("Timeout must be between 1 and 600 seconds")
    if DB != "vitanex_performance_test":
        raise RuntimeError("Unexpected clone database name")
    identities = check_catalog()
    output = Path(args.output) / (
        "adherence_query_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    )
    output.mkdir(parents=True, exist_ok=False)

    def sql(db, statement):
        result = subprocess.run(
            ["docker", "exec", "-i", args.container, "psql", "-X", "-q", "-A",
             "-t", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", db],
            input=statement, text=True, encoding="utf-8", capture_output=True
        )
        if result.returncode:
            (output / "last_error.txt").write_text(result.stderr, encoding="utf-8")
            raise RuntimeError(result.stderr.strip() or "psql command failed")
        return result.stdout.strip()

    print("Verifying local synthetic clone (read-only)...", flush=True)
    print("Output:", output, flush=True)
    source = table_metrics(sql, args.source, output, "source_tables.csv")
    clone = table_metrics(sql, DB, output, "clone_tables.csv")
    if source != clone or source.get("vital_reading", 0) < 1_000_000:
        raise RuntimeError("Clone row counts differ or minimum fixture size not met.")
    schema_query = """BEGIN READ ONLY;
       SELECT json_build_object(
           'database', current_database(),
           'server_version', current_setting('server_version'),
           'indexes', (SELECT json_agg(indexdef ORDER BY indexname)
                       FROM pg_indexes WHERE schemaname = 'public'),
           'selected_index_present',
              to_regclass('public.idx_occurrence_schedule_due') IS NOT NULL);
       ROLLBACK;"""
    source_schema = json.loads(sql(args.source, schema_query))
    clone_schema = json.loads(sql(DB, schema_query))
    if (clone_schema["database"] != DB or
            not clone_schema["selected_index_present"] or
            source_schema["indexes"] != clone_schema["indexes"]):
        raise RuntimeError("Source and clone index definitions differ or baseline index is missing.")
    write_json(output / "environment.json", {"source": source_schema, "clone": clone_schema,
                                              "runs": args.runs, "vital_type_id": args.vital_type_id,
                                              "notes": "Counts/index definitions matched; not a full data checksum."})

    rows, checks = [], []
    for role in dict.fromkeys(args.roles):
        identity = identities[role]
        case_id = "PERF-06" if role == "patient" else "PERF-10"
        for label, vital in (("all_vitals", None), ("filtered_vital", args.vital_type_id)):
            scenario = f"{case_id}_{label}"
            queries = {v: query(role, identity, vital, v) for v in VARIANTS}
            write_json(output / f"{scenario}_queries.json", queries)
            print(f"{scenario}: Q0-Q4 (warm-up + {args.runs} interleaved runs each)...",
                  flush=True)
            statement = role_setup(role, identity, args.timeout_seconds)
            jobs = []

            def add(kind, variant, q):
                jobs.append((kind, variant))
                if kind in ("result", "empty"):
                    return counts_sql(q)
                options = "FORMAT JSON" if kind == "estimate" else "ANALYZE, BUFFERS, FORMAT JSON"
                return f"EXPLAIN ({options}) {q};\n"

            for v in VARIANTS:
                statement += add("result", v, queries[v])
                statement += add("estimate", v, queries[v])
            for v in VARIANTS:
                statement += add("warmup", v, queries[v])
            rng = random.Random(20261208)
            for _ in range(args.runs):
                order = list(VARIANTS)
                rng.shuffle(order)
                for v in order:
                    statement += add("measured", v, queries[v])
            # Future-only dates must produce exact all-zero counts.
            for v in VARIANTS:
                statement += add("empty", v, query(role, identity, vital, v,
                                                   "2099-01-01", "2099-01-01"))
            objects = decode_stream(sql(DB, statement + "ROLLBACK;"))
            if len(objects) != len(jobs) + 1:
                raise RuntimeError("Unexpected number of JSON results from psql")
            meta = objects[0]
            write_json(output / f"{scenario}_context.json", meta)
            grouped = {v: {"measured": []} for v in VARIANTS}
            for (kind, v), obj in zip(jobs, objects[1:]):
                if kind == "measured":
                    grouped[v][kind].append(obj[0])
                elif kind == "warmup":
                    grouped[v][kind] = obj[0]
                else:
                    grouped[v][kind] = obj
            base = validate_counts(grouped["Q0"]["result"])
            base_ms = statistics.median(x["Execution Time"] for x in grouped["Q0"]["measured"])
            if not sum(base.values()):
                print(f"WARNING: {scenario} baseline is empty, not meaningful performance evidence.",
                      flush=True)
            equivalent_all = True
            for v, data in grouped.items():
                value = validate_counts(data["result"])
                empty = validate_counts(data["empty"])
                equivalent = value == base
                empty_pass = all(n == 0 for n in empty.values())
                equivalent_all &= equivalent and empty_pass
                checks.append(dict(scenario=scenario, variant=v, **value,
                                   result_equivalent=equivalent, empty_range_pass=empty_pass))
                plans = data["measured"]
                times = sorted(x["Execution Time"] for x in plans)
                med = statistics.median(times)
                all_nodes = [n for x in plans for n in nodes(x["Plan"])]
                rows.append(dict(
                    test=case_id, scenario=scenario, role=role, identity=identity,
                    vital_type_id=vital, variant=v, result_equivalent=equivalent,
                    empty_range_pass=empty_pass, baseline_nonempty=bool(sum(base.values())),
                    runs=len(times), median_ms=med, min_ms=times[0], max_ms=times[-1],
                    p95_ms=times[math.ceil(.95 * len(times)) - 1],
                    median_planning_ms=statistics.median(x["Planning Time"] for x in plans),
                    median_shared_hit=statistics.median(x["Plan"].get("Shared Hit Blocks", 0) for x in plans),
                    median_shared_read=statistics.median(x["Plan"].get("Shared Read Blocks", 0) for x in plans),
                    completed=value["completed"], missed=value["missed"], pending_due=value["pending_due"],
                    scan_types="; ".join(sorted({n["Node Type"] for n in all_nodes if "Scan" in n["Node Type"]})),
                    indexes_used="; ".join(sorted({n["Index Name"] for n in all_nodes if "Index Name" in n})),
                    improvement_pct_vs_current=round(100 * (base_ms-med)/base_ms, 2)
                    if equivalent and base_ms and sum(base.values()) else ""
                ))
                write_json(output / f"{scenario}_{v}.json", [data["warmup"]] + plans)
                write_json(output / f"{scenario}_{v}_estimate.json", data["estimate"])
            write_csv(output / "comparison.csv", rows)
            write_csv(output / "correctness.csv", checks)
            if not equivalent_all:
                raise RuntimeError(f"Result mismatch or empty-range failure in {scenario}; inspect correctness.csv.")
            print(f"{scenario}: PASS (exact counts and empty-range checks)", flush=True)
    # Reconfirm index definitions after the read-only transactions.
    after = json.loads(sql(DB, schema_query))
    if after != clone_schema:
        raise RuntimeError("Clone index definitions changed during comparison.")
    print("Completed:", output, flush=True)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
