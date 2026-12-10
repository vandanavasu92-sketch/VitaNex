"""Run a finite synthetic batch locally, under supervision, or on a production schedule."""

import argparse
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from time import monotonic

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.schemas.vitals import VitalReadingCreate
from backend.services.alert_engine import _evaluate_rule
from backend.services.occurrence_schedule import iter_due_times, iter_occurrence_slots
from backend.services.simulation_storage import (
    estimate_growth,
    local_postgres_storage,
    operator_project_storage,
    project_storage_decision,
    storage_decision,
)
from data.generators.monitoring_data import (
    generate_blood_pressure_detail,
    generate_numeric_vital_value,
    generate_reading_context_records,
    generate_sleep_session_detail,
    generate_step_aggregate_detail,
)


MAX_SLOTS = 6000
MAX_RULE_EVALUATIONS = 6000
MAX_OCCURRENCE_EVALUATIONS = 12000
PRODUCTION_LOGIN = "vitanex_simulation_login"
PRODUCTION_END_DATE = date(2026, 12, 25)
PRODUCTION_CUTOFF = datetime.combine(PRODUCTION_END_DATE + timedelta(days=1), datetime.min.time(), timezone.utc)


class SimulationError(Exception):
    """A fixed, non-sensitive configuration or batch failure code."""


@dataclass(frozen=True)
class Configuration:
    enabled: bool
    interval: timedelta
    warning_mb: Decimal
    stop_mb: Decimal
    end_date: date | None
    target: str

    @classmethod
    def from_environment(cls, env):
        try:
            enabled = env.get("SIMULATION_ENABLED", "false").lower()
            interval = int(env.get("SIMULATION_INTERVAL_HOURS", "12"))
            warning = Decimal(env.get("SIMULATION_STORAGE_WARNING_MB", "800"))
            stop = Decimal(env.get("SIMULATION_STORAGE_STOP_MB", "850"))
            target = env.get("SIMULATION_TARGET", "local")
            end = env.get("SIMULATION_END_DATE")
            end_date = date.fromisoformat(end) if end else None
            if (
                target not in {"local", "production"}
                or enabled not in {"true", "false"}
                or not 1 <= interval <= 24
                or not warning.is_finite()
                or not stop.is_finite()
                or not 0 < warning < stop
                or (target == "production" and (
                    warning > 800 or stop > 850
                    or (end_date is not None and end_date > PRODUCTION_END_DATE)
                ))
            ):
                raise ValueError
        except (ValueError, InvalidOperation):
            raise SimulationError("invalid_simulation_configuration") from None
        return cls(
            enabled == "true", timedelta(hours=interval), warning, stop, end_date,
            target,
        )

    def suspension(self, now, dry_run):
        if dry_run:
            return None
        if not self.enabled:
            return "simulation_disabled"
        if self.end_date is None:
            return "end_date_required"
        if now.date() > self.end_date:
            return "simulation_expired"
        return None


def local_connection(env):
    host = env.get("SIMULATION_DB_HOST", "127.0.0.1")
    name = env.get("SIMULATION_DB_NAME", "")
    user = env.get("SIMULATION_DB_USER", "")
    password = env.get("SIMULATION_DB_PASSWORD", "")
    try:
        port = int(env.get("SIMULATION_DB_PORT", "5432"))
    except ValueError:
        raise SimulationError("invalid_local_database_configuration") from None
    if (
        host not in {"127.0.0.1", "::1"}
        or not re.fullmatch(r"[A-Za-z0-9_]{1,63}", name)
        or not re.fullmatch(r"[A-Za-z0-9_]{1,63}", user)
        or not password or not 1 <= port <= 65535
    ):
        raise SimulationError("invalid_local_database_configuration")
    # No dotenv or application DB_* settings. Explicit addresses prevent use
    # of a PGHOST or PGSERVICE host supplied by the ambient environment.
    return psycopg.connect(
        host=host, hostaddr=host, port=port, dbname=name, user=user, password=password,
        connect_timeout=5, row_factory=dict_row,
    )


def production_connection(env):
    host = env.get("SIMULATION_PRODUCTION_DB_HOST", "")
    name = env.get("SIMULATION_PRODUCTION_DB_NAME", "")
    user = env.get("SIMULATION_PRODUCTION_DB_USER", "")
    password = env.get("SIMULATION_PRODUCTION_DB_PASSWORD", "")
    root_cert = env.get("SIMULATION_PRODUCTION_SSL_ROOT_CERT", "system")
    if (
        not re.fullmatch(r"ep-[a-z0-9-]+(?:\.[a-z0-9-]+)+\.neon\.tech", host)
        or host.split(".", 1)[0].endswith("-pooler")
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", name)
        or user != PRODUCTION_LOGIN
        or not password
        or (root_cert != "system" and not os.path.isabs(root_cert))
    ):
        raise SimulationError("invalid_production_database_configuration")
    return psycopg.connect(
        host=host, hostaddr="", port=5432, dbname=name, user=user, password=password,
        sslmode="verify-full", sslrootcert=root_cert, channel_binding="require",
        gssencmode="disable", sslcertmode="disable", options="",
        connect_timeout=10, row_factory=dict_row,
    )


def require_production_tls(conn):
    if not conn.pgconn.ssl_in_use:
        raise SimulationError("production_client_tls_required")


def window_start(initial, end, checkpoint, interval):
    if initial:
        return end - timedelta(days=7)
    if checkpoint is None:
        return end - interval
    return max(checkpoint, end - min(2 * interval, timedelta(hours=24)))


def build_slots(schedules, start, end, initial):
    readings = {}
    occurrences = defaultdict(list)
    for schedule in schedules:
        schedule_id = schedule["schedule_id"]
        # A copy is used only as a reading template. Occurrences always
        # use the actual, unchanged monitoring schedule.
        template = dict(schedule)
        if initial:
            template.pop("effective_from")
        for due in iter_due_times(template, start, end):
            if len(readings) >= MAX_SLOTS:
                raise SimulationError("reading_slot_limit")
            readings[schedule_id, due] = schedule
        for slot in iter_occurrence_slots(schedule, start, end):
            occurrences[schedule_id].append(slot["due_at"])
    return readings, occurrences


def reading_payload(schedule, due):
    vital_type = schedule["vital_type_id"]
    # Stable per schedule and due time, including on a rolled-back attempt.
    rng = random.Random(f'{schedule["schedule_id"]}:{due.isoformat()}')
    values = {}
    if vital_type == 1:
        values["blood_pressure"] = generate_blood_pressure_detail(rng)
    elif vital_type == 8:
        detail = generate_step_aggregate_detail(1, due.date(), rng)
        values["steps"] = {
            key: detail[key] for key in (
                "activity_date", "total_steps", "completeness_status", "activity_type"
            )
        }
    elif vital_type == 9:
        detail = generate_sleep_session_detail(1, due, rng)
        values["sleep"] = {
            key: detail[key] for key in ("sleep_start", "sleep_end", "session_type")
        }
    else:
        values["numeric_value"] = generate_numeric_vital_value(vital_type, rng)
    contexts = [
        {"context_type": item["context_type"], "context_value": item["context_value"]}
        for item in generate_reading_context_records(1, vital_type, rng)
    ]
    reading = VitalReadingCreate(
        vital_type_id=vital_type, recorded_at=due,
        source=schedule["expected_source"], device_id=schedule["device_id"],
        contexts=contexts, **values,
    )
    payload = {"contexts": {item.context_type: item.context_value for item in reading.contexts}}
    if reading.numeric_value is not None:
        payload["numeric_value"] = str(reading.numeric_value)
    for detail in (reading.blood_pressure, reading.steps, reading.sleep):
        if detail is not None:
            payload.update(detail.model_dump(mode="json"))
    return payload


def clinical_rules(cur):
    cur.execute("SELECT * FROM simulation.eligible_rule ORDER BY rule_id LIMIT %s", (MAX_RULE_EVALUATIONS + 1,))
    grouped = defaultdict(list)
    for index, rule in enumerate(cur):
        if index == MAX_RULE_EVALUATIONS:
            raise SimulationError("eligible_rule_limit")
        grouped[rule["plan_id"], rule["vital_type_id"]].append(rule)
    return grouped


def evaluate_clinical_readings(cur, readings, rules, summary):
    for reading, schedule in sorted(readings, key=lambda item: (item[0]["recorded_at"], item[0]["reading_id"])):
        summary["clinical_readings_evaluated"] += 1
        for rule in rules[schedule["plan_id"], schedule["vital_type_id"]]:
            result = _evaluate_rule(cur, reading, rule)
            if result is None:
                continue
            kind, observed, baseline, details = result
            cur.execute(
                "SELECT * FROM simulation.record_alert(%s, %s, %s, %s, %s, %s)",
                (reading["reading_id"], rule["rule_id"], kind, observed, baseline, Jsonb(details)),
            )
            effects = cur.fetchone()
            summary["alerts_created_or_updated"] += effects["alerts"]
            summary["evidence_created"] += effects["evidence"]
            summary["notifications_generated"] += effects["generated"]
            summary["notifications_dispatched"] += effects["dispatched"]


def run_batch(cur, config, initial, dry_run, summary, storage_provider, *, project_storage=None, scheduled=False):
    if dry_run:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    cur.execute("SET LOCAL search_path = pg_catalog, public, pg_temp")
    cur.execute("SET LOCAL TIME ZONE 'UTC'")
    cur.execute("SET LOCAL statement_timeout = '30s'")
    cur.execute("SET LOCAL lock_timeout = '5s'")
    cur.execute("SET LOCAL idle_in_transaction_session_timeout = '30s'")
    cur.execute("""
        SELECT NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication)
            AND NOT EXISTS (
                SELECT FROM pg_roles other
                WHERE other.rolname NOT IN (session_user, 'vitanex_simulation')
                  AND pg_has_role(session_user, other.oid, 'MEMBER')
            )
            AS restricted
        FROM pg_roles WHERE rolname = session_user
    """)
    if not cur.fetchone()["restricted"]:
        raise SimulationError("unsafe_simulation_login")
    if config.target == "production":
        cur.execute("""
            SELECT session_user = %s
                AND NOT EXISTS (
                    SELECT FROM pg_database d JOIN pg_roles r ON r.oid = d.datdba
                    WHERE d.datname = current_database() AND r.rolname = session_user
                )
                AND NOT EXISTS (
                    SELECT FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner
                    WHERE n.nspname IN ('public', 'simulation') AND r.rolname = session_user
                )
                AND EXISTS (
                    SELECT FROM pg_auth_members m
                    JOIN pg_roles member ON member.oid = m.member
                    JOIN pg_roles granted ON granted.oid = m.roleid
                    WHERE member.rolname = session_user AND granted.rolname = 'vitanex_simulation'
                      AND NOT m.inherit_option AND m.set_option AND NOT m.admin_option
                ) AS restricted
        """, (PRODUCTION_LOGIN,))
        if not cur.fetchone()["restricted"]:
            raise SimulationError("unsafe_simulation_login")
    cur.execute("SET LOCAL ROLE vitanex_simulation")

    if not dry_run:
        cur.execute("SELECT pg_try_advisory_xact_lock(72631, 3) AS locked")
        if not cur.fetchone()["locked"]:
            return "overlapping_execution"
        cur.execute("SELECT pg_advisory_xact_lock(72631, 2)")
    cur.execute("""
        SELECT clock_timestamp() AS now, c.*,
               coalesce((SELECT enabled FROM simulation.execution_control WHERE singleton), false)
                   AS database_execution_enabled
        FROM simulation.checkpoint c
    """)
    state = cur.fetchone()
    end = state["now"]
    reason = config.suspension(end, dry_run)
    if reason:
        return reason
    summary["database_execution_enabled"] = state["database_execution_enabled"]
    if not dry_run and not state["database_execution_enabled"]:
        return "database_execution_disabled"
    if initial and state["initial_end"] is not None:
        return "initial_refresh_already_completed"
    if scheduled:
        cur.execute("""
            SELECT expires_at, EXISTS (
                SELECT 1 FROM pg_trigger
                WHERE tgrelid = 'simulation.execution_control'::regclass
                  AND tgname = 'simulation_commit_deadline' AND tgenabled IN ('O', 'A')
                  AND tgdeferrable AND tginitdeferred
            ) AS commit_guard_enabled
            FROM simulation.execution_control WHERE singleton
        """)
        deadline = cur.fetchone()
        if not deadline or not deadline["commit_guard_enabled"] or not deadline["expires_at"] <= PRODUCTION_CUTOFF:
            return "database_expiration_guard_required"
        summary["database_expiration_utc"] = deadline["expires_at"].isoformat()
        if end >= deadline["expires_at"]:
            return "simulation_expired"
        if (state["initial_end"] is None or state["incremental_end"] is None
                or state["incremental_end"] < state["initial_end"]):
            return "production_checkpoint_required"

    checkpoint = state["incremental_end"]
    start = window_start(initial, end, checkpoint, config.interval)
    summary.update(
        window_start=start.isoformat(),
        window_end=end.isoformat(),
        catchup_limited=bool(not initial and checkpoint and checkpoint < start),
    )
    if start >= end:
        return "no_new_window"
    cur.execute("""
        SELECT * FROM simulation.eligible_schedule
        WHERE effective_from <= %s
        ORDER BY schedule_id LIMIT %s
    """, (end, MAX_SLOTS + 1))
    schedules = cur.fetchall()
    summary["eligible_patients"] = len({row["patient_id"] for row in schedules})
    summary["eligible_schedules"] = len(schedules)
    if len(schedules) > MAX_SLOTS:
        raise SimulationError("eligible_schedule_limit")
    readings, occurrences = build_slots(schedules, start, end, initial)
    cur.execute(
        "SELECT * FROM simulation.plan_slots(%s, %s)",
        (Jsonb([{"schedule_id": key, "due_at": due.isoformat()} for key, due in readings]), initial),
    )
    planned_rows = cur.fetchall()
    if len(planned_rows) != len(readings):
        return "eligibility_changed"
    planned = []
    proposed_breakdown = Counter()
    inserted_breakdown = Counter()
    rules = defaultdict(list) if initial else clinical_rules(cur)
    rule_count = 0
    current_cutoff = end - config.interval
    upcoming_occurrences = 0
    ineligible_devices = set()
    for row in planned_rows:
        key = row["schedule_id"], row["due_at"]
        schedule = readings[key]
        upcoming_occurrences += not row["occurrence_exists"] and key[1] >= schedule["effective_from"]
        if row["status"] == "proposed":
            planned.append((key, schedule))
            proposed_breakdown[breakdown_key(schedule)] += 1
            if key[1] >= current_cutoff:
                rule_count += len(rules[schedule["plan_id"], schedule["vital_type_id"]])
        else:
            record_skip(summary, row["status"])
            if row["status"] == "device_skipped":
                ineligible_devices.add(schedule["device_id"])
    summary.update(
        proposed_readings=len(planned),
        proposed_by_vital_and_source=dict(proposed_breakdown),
        proposed_occurrences=upcoming_occurrences,
        proposed_rule_evaluations=rule_count,
        ineligible_devices_skipped=len(ineligible_devices),
    )
    if rule_count > MAX_RULE_EVALUATIONS:
        return "clinical_rule_evaluation_limit"
    cur.execute("SELECT simulation.count_pending(%s, %s) AS pending", (start, end))
    evaluable_occurrences = cur.fetchone()["pending"] + upcoming_occurrences
    if evaluable_occurrences > MAX_OCCURRENCE_EVALUATIONS:
        return "occurrence_evaluation_limit"

    cur.execute("SAVEPOINT storage_measurement")
    try:
        sample = storage_provider(cur)
    except Exception:
        # Recover the transaction even if the PostgreSQL measurement failed.
        cur.execute("ROLLBACK TO SAVEPOINT storage_measurement")
        sample = None
    finally:
        cur.execute("RELEASE SAVEPOINT storage_measurement")
    planned_device_syncs = len({
        schedule["device_id"] for _, schedule in planned if schedule["device_id"] is not None
    })
    summary["proposed_device_syncs"] = planned_device_syncs
    growth = estimate_growth(len(planned), evaluable_occurrences, rule_count, device_syncs=planned_device_syncs)
    storage_checked_at = datetime.now(timezone.utc)
    metrics, reason = storage_decision(sample, storage_checked_at, growth, config.warning_mb, config.stop_mb)
    summary.update(metrics)
    if config.target == "production" and not scheduled:
        project_metrics, project_reason = project_storage_decision(
            project_storage, storage_checked_at, growth, config.warning_mb, config.stop_mb,
        )
        summary["project_storage"] = project_metrics
        summary["storage_warning"] = summary.get("storage_warning", False) or project_metrics.get("storage_warning", False)
        if project_reason and not reason:
            summary["storage_suspension_source"] = "operator_verified_project_storage"
            reason = project_reason
    if reason:
        return reason
    if dry_run:
        return None

    clinical = []
    for (schedule_id, due), schedule in planned:
        payload = reading_payload(schedule, due)
        cur.execute(
            "SELECT * FROM simulation.insert_reading(%s, %s, %s, %s)",
            (schedule_id, due, initial, Jsonb(payload)),
        )
        result = cur.fetchone()
        if result["status"] != "inserted":
            record_skip(summary, result["status"])
            if result["status"] == "device_skipped":
                ineligible_devices.add(schedule["device_id"])
            continue
        summary["inserted_readings"] += 1
        inserted_breakdown[breakdown_key(schedule)] += 1
        if not initial and due >= current_cutoff and schedule["vital_type_id"] <= 7:
            clinical.append((
                dict(payload, reading_id=result["reading_id"], patient_id=schedule["patient_id"],
                     vital_type_id=schedule["vital_type_id"], recorded_at=due),
                schedule,
            ))
    summary["inserted_by_vital_and_source"] = dict(inserted_breakdown)
    evaluate_clinical_readings(cur, clinical, rules, summary)
    # Evaluate only after all the measurements have been recorded.
    cur.execute(
        "SELECT * FROM simulation.process_occurrences(%s, %s, %s)",
        (Jsonb([
            {"schedule_id": schedule_id, "due_at": due.isoformat()}
            for schedule_id, dues in occurrences.items()
            for due in dues
        ]), start, end),
    )
    for key, value in cur.fetchone().items():
        summary[f"occurrences_{key}"] = value
    summary["ineligible_devices_skipped"] = len(ineligible_devices)
    if config.suspension(datetime.now(timezone.utc), False):
        raise SimulationError("simulation_expired_during_batch")
    cur.execute("SELECT simulation.finish_batch(%s, %s)", (initial, end))
    return None


def breakdown_key(schedule):
    return f'{schedule["vital_type_id"]}:{schedule["expected_source"]}'


def record_skip(summary, status):
    counter = {
        "existing": "existing_readings_skipped",
        "duplicate": "duplicate_generation_prevented",
        "device_skipped": "ineligible_device_slots_skipped",
    }[status]
    summary[counter] += 1


EFFECT_COUNTERS = (
    "inserted_readings", "occurrences_created", "occurrences_evaluated",
    "occurrences_completed", "occurrences_reconciled", "occurrences_missed",
    "clinical_readings_evaluated", "alerts_created_or_updated", "evidence_created",
    "notifications_generated", "notifications_dispatched",
)


def execute(mode, dry_run, env, *, supervised=False, connect=None, storage_provider=local_postgres_storage):
    started = datetime.now(timezone.utc)
    timer = monotonic()
    summary = dict.fromkeys(EFFECT_COUNTERS, 0)
    summary.update(
        mode=mode, dry_run=dry_run, started_at=started.isoformat(),
        status="success", eligible_patients=0, eligible_schedules=0, proposed_readings=0,
        existing_readings_skipped=0, duplicate_generation_prevented=0,
        ineligible_device_slots_skipped=0, ineligible_devices_skipped=0, storage_warning=False,
        proposed_by_vital_and_source={}, inserted_by_vital_and_source={},
    )
    exit_code = 0
    try:
        if mode not in {"initial-refresh", "incremental", "scheduled-incremental"}:
            raise SimulationError("invalid_simulation_mode")
        config = Configuration.from_environment(env)
        scheduled = mode == "scheduled-incremental"
        reason = config.suspension(started, dry_run)
        project_storage = None
        event = env.get("GITHUB_EVENT_NAME")
        if config.target == "production" and event == "workflow_dispatch" and not dry_run:
            reason = "production_manual_dispatch_read_only"
        elif scheduled:
            if (supervised or config.target != "production" or config.interval != timedelta(hours=12)
                    or env.get("GITHUB_ACTIONS") != "true" or event not in {"schedule", "workflow_dispatch"}
                    or env.get("GITHUB_REF") != "refs/heads/main"):
                reason = "production_scheduled_context_required"
            elif config.end_date is None:
                reason = "end_date_required"
            elif started.date() > config.end_date:
                reason = "simulation_expired"
        elif config.target == "production":
            if not supervised:
                reason = "production_supervision_required"
            elif not reason:
                project_storage = operator_project_storage(env)
                metrics, reason = project_storage_decision(
                    project_storage, started, 0, config.warning_mb, config.stop_mb,
                )
                summary["project_storage"] = metrics
                summary["storage_warning"] = metrics.get("storage_warning", False)
                if reason:
                    summary["storage_suspension_source"] = "operator_verified_project_storage"
        if not reason:
            connection = connect or (production_connection if config.target == "production" else local_connection)
            with connection(env) as conn, conn.cursor() as cur:
                if config.target == "production":
                    require_production_tls(conn)
                    summary["client_tls_verified"] = True
                reason = run_batch(
                    cur, config, mode == "initial-refresh", dry_run, summary, storage_provider,
                    project_storage=project_storage, scheduled=scheduled,
                )
                if not reason and not dry_run and config.suspension(datetime.now(timezone.utc), False):
                    raise SimulationError("simulation_expired_during_batch")
        if reason:
            summary.update(status="skipped", reason=reason)
            if reason not in {
                "simulation_disabled", "simulation_expired", "initial_refresh_already_completed",
                "overlapping_execution", "no_new_window",
            }:
                exit_code = 3
    except (Exception, KeyboardInterrupt) as exc:
        # Connection and data errors can contain customer data or credentials.
        # On failure the connection context rolls back the batch.
        summary.update(dict.fromkeys(EFFECT_COUNTERS, 0))
        summary["inserted_by_vital_and_source"] = {}
        summary.update(status="failure", reason=str(exc) if isinstance(exc, SimulationError) else type(exc).__name__)
        if isinstance(exc, psycopg.Error) and exc.sqlstate:
            summary["sqlstate"] = exc.sqlstate
        exit_code = 130 if isinstance(exc, KeyboardInterrupt) else 1
    summary.update(
        ended_at=datetime.now(timezone.utc).isoformat(),
        duration_seconds=round(monotonic() - timer, 3),
    )
    return exit_code, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("initial-refresh", "incremental", "scheduled-incremental"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--supervised", action="store_true", help="Confirm operator supervision for a production batch.")
    args = parser.parse_args()
    supervised = args.supervised
    if args.mode == "incremental" and os.environ.get("SIMULATION_TARGET") == "production":
        supervised = supervised and sys.stdin.isatty()
    code, summary = execute(args.mode, args.dry_run, os.environ, supervised=supervised)
    print(json.dumps(summary, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
