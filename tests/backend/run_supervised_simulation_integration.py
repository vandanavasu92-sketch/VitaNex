"""Rehearse supervised incremental mode on the retained local PostgreSQL fixture."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from psycopg import sql

from run_dashboard_trends_integration import DATABASE, add_patient, fixture_connection, scalar
from run_simulation_integration import LOGIN
from backend.services import simulation
from backend.services.simulation_storage import StorageSample


def run(db):
    assert scalar(db, "SELECT current_database()") == DATABASE and db.info.server_version == 180007

    @contextmanager
    def fixture_connector(_env):
        db.execute(sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(LOGIN)))
        try:
            with db.transaction():
                yield db
        finally:
            db.execute("RESET SESSION AUTHORIZATION")

    def invoke(*, dry_run=False, supervised=True, amount="775.65", age=0, end="2026-12-25", **kwargs):
        config = {
            "SIMULATION_TARGET": "production",
            "SIMULATION_ENABLED": "true",
            "SIMULATION_END_DATE": end,
            "SIMULATION_PROJECT_STORAGE_MB": amount,
            "SIMULATION_PROJECT_STORAGE_MEASURED_AT": (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat(),
        }
        # Keep all role checks enabled. Only substitute the local fixture's dedicated
        # login name and skip the transport check on the isolated loopback connection.
        with patch.object(simulation, "PRODUCTION_LOGIN", LOGIN), patch.object(simulation, "require_production_tls"):
            return simulation.execute("incremental", dry_run, config, supervised=supervised,
                                      connect=fixture_connector, **kwargs)

    def read_only_storage(cur):
        cur.execute("SHOW transaction_read_only")
        assert cur.fetchone()["transaction_read_only"] == "on"
        return simulation.local_postgres_storage(cur)

    original_checkpoint = db.execute("SELECT * FROM simulation.checkpoint").fetchone()
    code, summary = invoke(dry_run=True, storage_provider=read_only_storage)
    assert code == 0 and summary["status"] == "success", summary
    assert summary["storage_source"] == "postgres_database_size" and summary["inserted_readings"] == 0
    assert db.execute("SELECT * FROM simulation.checkpoint").fetchone() == original_checkpoint
    print("PASS supervised preview runs in a PostgreSQL read-only transaction with both storage sources")

    with db.transaction(force_rollback=True):
        schedules = {}
        for label, clinician, allow in (("approved", 34, True), ("unlisted", 34, False), ("out of scope", 35, True)):
            patient = add_patient(db, clinician, label)
            plan = scalar(db, """INSERT INTO public.monitoring_plan(patient_id, clinician_id, plan_name, start_date)
                VALUES (%s,%s,'Supervised simulation fixture', (now() AT TIME ZONE 'UTC')::date-1)
                RETURNING plan_id""", (patient, clinician))
            schedules[label] = scalar(db, """INSERT INTO public.monitoring_schedule
                (plan_id,vital_type_id,frequency_type,interval_minutes,expected_source,effective_from)
                VALUES (%s,2,'INTERVAL',1440,'MANUAL',now()-interval '2 days') RETURNING schedule_id""", (plan,))
            if allow:
                db.execute("INSERT INTO simulation.approved_patient VALUES (%s)", (patient,))

        db.execute("""UPDATE simulation.checkpoint SET incremental_end =
            date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'""")
        db.execute("UPDATE simulation.execution_control SET enabled=false WHERE singleton")
        before = db.execute("SELECT * FROM simulation.checkpoint").fetchone()
        code, summary = invoke()
        assert code == 3 and summary["reason"] == "database_execution_disabled", summary
        db.execute("UPDATE simulation.execution_control SET enabled=true WHERE singleton")

        def sql_near_stop(_cur):
            return StorageSample(849_999_900, datetime.now(timezone.utc), "fixture_sql_boundary")

        for kwargs, expected in (
            ({"supervised": False}, "production_supervision_required"),
            ({"amount": ""}, "storage_metric_unavailable_or_invalid"),
            ({"age": 121}, "storage_metric_unavailable_or_invalid"),
            ({"amount": "850"}, "storage_stop_threshold"),
            ({"amount": "849.9999"}, "projected_storage_stop_threshold"),
            ({"storage_provider": sql_near_stop}, "projected_storage_stop_threshold"),
        ):
            code, summary = invoke(**kwargs)
            assert code == 3 and summary["reason"] == expected and summary["inserted_readings"] == 0, summary
        assert db.execute("SELECT * FROM simulation.checkpoint").fetchone() == before
        print("PASS execution switch, unattended rejection, missing and stale samples, hard stop and independent projections")

        code, summary = invoke(amount="800")
        assert code == 0 and summary["status"] == "success" and summary["storage_warning"], summary
        assert summary["storage_source"] == "postgres_database_size", summary
        assert summary["project_storage"]["storage_source"] == "operator_verified_project_storage", summary

        def counts():
            return [scalar(db, "SELECT count(*) FROM simulation.reading_origin WHERE schedule_id=%s", (schedule,))
                    for schedule in schedules.values()]

        assert counts() == [1, 0, 0]
        assert scalar(db, """SELECT count(*) FROM public.scheduled_reading_occurrence
            WHERE schedule_id=%s AND status='COMPLETED'""", (schedules["approved"],)) == 1
        after = db.execute("SELECT * FROM simulation.checkpoint").fetchone()
        assert after["initial_end"] == before["initial_end"] and after["incremental_end"] > before["incremental_end"]
        code, summary = invoke()
        assert code == 0 and summary["status"] == "success" and counts() == [1, 0, 0], summary
        print("PASS supervised write, approved patient scope, occurrence match, incremental checkpoint and duplicate retry")

    assert db.execute("SELECT * FROM simulation.checkpoint").fetchone() == original_checkpoint
    print("PASS isolated rollback restored the original simulation checkpoint")


if __name__ == "__main__":
    with fixture_connection() as connection:
        run(connection)
