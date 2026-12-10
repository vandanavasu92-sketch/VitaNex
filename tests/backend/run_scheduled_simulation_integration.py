"""Rollback-only scheduled simulation and real commit-deadline checks on local PostgreSQL 18.7."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from psycopg import errors, sql

from run_dashboard_trends_integration import DATABASE, ROOT, add_patient, fixture_connection, scalar
from run_simulation_integration import LOGIN
from backend.services import simulation
from backend.services.simulation_storage import StorageSample


def apply(db, filename):
    source = (ROOT / "database/migrations" / filename).read_text()
    db.execute(source.split("BEGIN;", 1)[1].rsplit("COMMIT;", 1)[0])


def seed(db):
    schedules = []
    device = None
    for index, (assignment, allow) in enumerate(((34, True), (34, False), (35, True))):
        patient = add_patient(db, assignment, "Scheduled fixture")
        if allow:
            db.execute("INSERT INTO simulation.approved_patient VALUES (%s)", (patient,))
        plan = scalar(db, """INSERT INTO public.monitoring_plan
            (patient_id, clinician_id, plan_name, start_date)
            VALUES (%s,%s,'Scheduled fixture', (now() AT TIME ZONE 'UTC')::date-1)
            RETURNING plan_id""", (patient, assignment))
        if index == 0:
            device = scalar(db, """INSERT INTO public.device
                (patient_id,device_type,device_name,device_identifier,current_status)
                VALUES (%s,'SMARTWATCH','Fixture watch',%s,'CONNECTED') RETURNING device_id""",
                            (patient, uuid4().hex))
            db.execute("""INSERT INTO public.alert_rule
                (plan_id,vital_type_id,rule_type,low_limit,severity)
                VALUES (%s,2,'THRESHOLD',250,'CRITICAL')""", (plan,))
        schedules.append(scalar(db, """INSERT INTO public.monitoring_schedule
            (plan_id,vital_type_id,frequency_type,interval_minutes,expected_source,device_id,effective_from)
            VALUES (%s,2,'INTERVAL',60,%s,%s,now()-interval '2 hours') RETURNING schedule_id""",
                                (plan, "DEVICE" if index == 0 else "MANUAL", device if index == 0 else None)))

    db.execute("""UPDATE simulation.checkpoint SET initial_end=now()-interval '2 days',
        incremental_end=date_trunc('hour', now())-interval '1 minute'""")
    return schedules, device


def connector_for(db):
    @contextmanager
    def connector(_env):
        db.execute(sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(LOGIN)))
        try:
            with db.transaction():
                yield db
        finally:
            db.execute("RESET SESSION AUTHORIZATION")

    return connector


def invoke(db, *, dry_run=False, event="schedule", enabled="true", **kwargs):
    env = {
        "SIMULATION_TARGET": "production",
        "SIMULATION_ENABLED": enabled,
        "SIMULATION_END_DATE": "2026-12-25",
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": event,
        "GITHUB_REF": "refs/heads/main",
    }
    # Local SQL transport is a fixture. Dedicated login authorization is real.
    # The independent TLS unit test exercises the same-connection libpq check.
    with patch.object(simulation, "PRODUCTION_LOGIN", LOGIN), patch.object(simulation, "require_production_tls"):
        return simulation.execute("scheduled-incremental", dry_run, env, connect=connector_for(db), **kwargs)


def fixed_storage(amount):
    return lambda _cur: StorageSample(amount, datetime.now(timezone.utc), "fixture_sql_size")


def check_batch(db):
    apply(db, "simulation_write_expiration.sql")
    try:
        with db.transaction():
            db.execute("UPDATE simulation.execution_control SET expires_at='2026-12-26 00:00:01+00'")
    except errors.CheckViolation:
        pass
    else:
        raise AssertionError("Database allowed an extension beyond the production cutoff")
    # The retained fixture predates the device sync migration.
    if not scalar(db, """SELECT EXISTS(SELECT FROM pg_trigger
            WHERE tgrelid='public.vital_reading'::regclass AND tgname='trg_record_simulated_sync')"""):
        apply(db, "simulated_device_sync.sql")
    schedules, device = seed(db)
    db.execute("UPDATE simulation.execution_control SET enabled=false WHERE singleton")
    before = db.execute("SELECT * FROM simulation.checkpoint").fetchone()
    code, summary = invoke(db)
    assert code == 3 and summary["reason"] == "database_execution_disabled", summary

    db.execute("UPDATE simulation.execution_control SET enabled=true WHERE singleton")
    with db.transaction(force_rollback=True):
        db.execute("UPDATE simulation.checkpoint SET initial_end=NULL")
        code, summary = invoke(db)
        assert code == 3 and summary["reason"] == "production_checkpoint_required", summary

    for storage, reason in (
        (fixed_storage(850_000_000), "storage_stop_threshold"),
        (fixed_storage(849_999_999), "projected_storage_stop_threshold"),
        (lambda _cur: None, "storage_metric_unavailable_or_invalid"),
    ):
        code, summary = invoke(db, storage_provider=storage)
        assert code == 3 and summary["reason"] == reason and not summary["inserted_readings"], summary
    assert db.execute("SELECT * FROM simulation.checkpoint").fetchone() == before
    assert scalar(db, "SELECT write_txid IS NULL FROM simulation.execution_control WHERE singleton")
    print("PASS scheduled switch, checkpoint prerequisites and independent SQL storage stops", flush=True)

    with db.transaction(force_rollback=True):
        db.execute("UPDATE simulation.execution_control SET expires_at=clock_timestamp()-interval '1 second'")
        code, summary = invoke(db)
        assert code == 0 and summary["reason"] == "simulation_expired", summary
        with connector_for(db)({}) as connection:
            connection.execute("SET LOCAL ROLE vitanex_simulation")
            try:
                with connection.transaction():
                    connection.execute("SELECT simulation.finish_batch(false, statement_timestamp())")
            except errors.ObjectNotInPrerequisiteState:
                pass
            else:
                raise AssertionError("Direct write passed an expired database gate")
    print("PASS expired database policy blocks the CLI and direct privileged writes", flush=True)

    code, summary = invoke(db, storage_provider=fixed_storage(800_000_000))
    assert code == 0 and summary["status"] == "success" and summary["storage_warning"], summary
    assert "project_storage" not in summary and summary["database_execution_enabled"], summary

    def counts():
        return [scalar(db, "SELECT count(*) FROM simulation.reading_origin WHERE schedule_id=%s", (sid,))
                for sid in schedules]

    assert counts() == [1, 0, 0]
    assert scalar(db, """SELECT count(*) FROM public.scheduled_reading_occurrence
        WHERE schedule_id=%s AND status='COMPLETED'""", (schedules[0],)) == 1
    assert scalar(db, """SELECT count(*) FROM public.alert_evidence e
        JOIN simulation.reading_origin o USING (reading_id) WHERE o.schedule_id=%s""", (schedules[0],)) == 1
    assert scalar(db, """SELECT count(*) FROM public.notification n
        JOIN public.alert_evidence e USING (alert_id) JOIN simulation.reading_origin o USING (reading_id)
        WHERE o.schedule_id=%s AND n.notification_type='CLINICAL_ALERT' AND n.status='SENT'""", (schedules[0],)) == 2
    assert scalar(db, """SELECT count(*) FROM public.device_status_history
        WHERE device_id=%s AND event_type='SYNC_SUCCESS'""", (device,)) == 1
    after = db.execute("SELECT * FROM simulation.checkpoint").fetchone()
    assert after["initial_end"] == before["initial_end"] and after["incremental_end"] > before["incremental_end"]
    code, summary = invoke(db)
    assert code == 0 and summary["status"] == "success" and counts() == [1, 0, 0], summary
    print("PASS scheduled write and retry, scope, occurrence match, evidence, sent notifications, device sync and checkpoint", flush=True)


def check_commit_rollback(db):
    before = db.execute("SELECT * FROM simulation.checkpoint").fetchone()
    try:
        with db.transaction():
            apply(db, "simulation_write_expiration.sql")
            db.execute("UPDATE simulation.execution_control SET enabled=true WHERE singleton")
            # The effective login calls a privileged write and can read the
            # deadline, but cannot change it. The fixture acts as the operator
            # and expires the gate after that write, to exercise real COMMIT.
            with connector_for(db)({}) as connection:
                connection.execute("SET LOCAL ROLE vitanex_simulation")
                connection.execute("SELECT simulation.finish_batch(false, statement_timestamp())")
            assert scalar(db, "SELECT write_txid IS NOT NULL FROM simulation.execution_control WHERE singleton")
            db.execute("UPDATE simulation.execution_control SET expires_at=clock_timestamp()-interval '1 second'")
    except errors.ObjectNotInPrerequisiteState as exc:
        assert exc.diag.message_primary == "Simulation database write deadline has passed", exc
    else:
        raise AssertionError("Deferred database deadline did not roll back COMMIT")
    assert db.execute("SELECT * FROM simulation.checkpoint").fetchone() == before
    assert not scalar(db, """SELECT EXISTS(SELECT FROM pg_trigger
        WHERE tgrelid='simulation.execution_control'::regclass AND tgname='simulation_commit_deadline')""")
    print("PASS actual COMMIT rejected by deferred deadline and rolled back checkpoint and migration", flush=True)


def check_manual_preview(db):
    assert scalar(db, "SELECT current_database()") == DATABASE and db.info.server_version == 180007
    assert not scalar(db, "SELECT enabled FROM simulation.execution_control WHERE singleton")
    checkpoint = db.execute("SELECT * FROM simulation.checkpoint").fetchone()
    has_deadline = scalar(db, """SELECT EXISTS (
        SELECT FROM pg_attribute WHERE attrelid='simulation.execution_control'::regclass
            AND attname='expires_at' AND NOT attisdropped)""")
    run_batch = simulation.run_batch

    class PreviewCursor:
        def __init__(self, cursor):
            self.cursor = cursor

        def __getattr__(self, name):
            return getattr(self.cursor, name)

        def __iter__(self):
            return iter(self.cursor)

        def execute(self, query, params=None):
            if not has_deadline and "SELECT expires_at, EXISTS (" in query:
                # Exercise the preview without applying a migration to the retained
                # fixture. Only the deadline metadata is substituted.
                query = "SELECT TIMESTAMPTZ '2026-12-26 00:00:00+00' AS expires_at, true AS commit_guard_enabled"
            return self.cursor.execute(query, params)

    def read_only_storage(cur):
        cur.execute("SHOW transaction_read_only")
        assert cur.fetchone()["transaction_read_only"] == "on"
        return simulation.local_postgres_storage(cur)

    def preview_batch(cur, *args, **kwargs):
        return run_batch(PreviewCursor(cur), *args, **kwargs)

    with patch.object(simulation, "run_batch", side_effect=preview_batch):
        code, summary = invoke(db, dry_run=True, event="workflow_dispatch", enabled="false",
                               storage_provider=read_only_storage)
    assert code == 0 and summary["status"] == "success", summary
    assert summary["database_execution_enabled"] is False and summary["dry_run"] is True
    assert "project_storage" not in summary and summary["storage_source"] == "postgres_database_size"
    assert all(summary[key] == 0 for key in simulation.EFFECT_COUNTERS), summary

    code, summary = invoke(db, dry_run=False, event="workflow_dispatch")
    assert code == 3 and summary["reason"] == "production_manual_dispatch_read_only", summary
    assert db.execute("SELECT * FROM simulation.checkpoint").fetchone() == checkpoint
    assert not scalar(db, "SELECT enabled FROM simulation.execution_control WHERE singleton")
    metadata = "database deadline" if has_deadline else "fixture deadline metadata substituted"
    print(f"PASS manual dispatch on real read-only PostgreSQL with switch disabled ({metadata}); writes blocked.", flush=True)


def run(db):
    assert scalar(db, "SELECT current_database()") == DATABASE and db.info.server_version == 180007
    with db.transaction(force_rollback=True):
        check_batch(db)
    check_commit_rollback(db)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual-preview", action="store_true",
                        help="Verify a manual preview on the retained fixture without applying migrations.")
    args = parser.parse_args()
    with fixture_connection() as connection:
        (check_manual_preview if args.manual_preview else run)(connection)
