"""Create a fresh, retained PostgreSQL fixture and test the simulation.

This runner uses a local Unix Docker socket, a new container, an exact database
name, a loopback-only port, and generated fixture credentials. It reads no .env
files and never resets, deletes, or reuses an existing database.
"""

import argparse
import os
import secrets
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.services.simulation import execute, local_connection


CONTAINER = "vitanex-simulation-test-20261208"
DATABASE = "vitanex_simulation_test_20261208"
LOGIN = "vitanex_simulation_test_login"
HOST = "127.0.0.1"
PORT = 55438
UTC = timezone.utc


def create_container(admin_password, container, database, port, image, pull_policy):
    docker_socket = Path.home() / ".docker" / "run" / "docker.sock"
    if not docker_socket.is_socket():
        docker_socket = Path("/var/run/docker.sock")
    if not docker_socket.is_socket():
        raise RuntimeError("Local Docker socket unavailable")
    docker = ["docker", "--host", f"unix://{docker_socket}"]
    names = subprocess.check_output(
        [*docker, "ps", "--all", "--filter", f"name=^/{container}$", "--format", "{{.Names}}"],
        text=True,
    ).splitlines()
    if container in names:
        raise RuntimeError(f"Test container already exists: {container}")
    with socket.socket() as probe:
        probe.bind((HOST, port))
    subprocess.run(
        [*docker, "run", "--detach", f"--pull={pull_policy}",
         "--name", container, "--publish", f"{HOST}:{port}:5432",
         "--env", "POSTGRES_PASSWORD", "--env", f"POSTGRES_DB={database}", image],
        env={**os.environ, "POSTGRES_PASSWORD": admin_password},
        check=True, stdout=subprocess.DEVNULL,
    )


def connect_admin(admin_password, database, port):
    deadline = monotonic() + 45
    while True:
        try:
            db = psycopg.connect(
                host=HOST, hostaddr=HOST, port=port, dbname=database, user="postgres",
                password=admin_password, connect_timeout=2, autocommit=True, row_factory=dict_row,
            )
        except psycopg.OperationalError:
            if monotonic() >= deadline:
                raise
            sleep(0.5)
        else:
            return db


def setup(db, login_password, database, expected_version):
    name = db.execute("SELECT current_database() AS name").fetchone()["name"]
    assert name == database
    print(f"Server version: {scalar(db, 'SHOW server_version')} ({db.info.server_version})", flush=True)
    assert db.info.server_version == expected_version
    assert db.execute("SELECT to_regclass('public.patient') IS NULL AS fresh").fetchone()["fresh"]
    setup_file = ROOT / "database" / "setup_database.sql"
    for line in setup_file.read_text().splitlines():
        if line.startswith("\\ir "):
            db.execute((setup_file.parent / line[4:]).read_text(encoding="utf-8-sig"), prepare=False)
    db.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}").format(
        sql.Identifier(LOGIN), sql.Literal(login_password),
    ))
    db.execute(sql.SQL("GRANT vitanex_simulation TO {}").format(sql.Identifier(LOGIN)))


def scalar(db, query, params=()):
    return next(iter(db.execute(query, params).fetchone().values()))


def assert_denied(conn, error, query, params=()):
    try:
        with conn.transaction():
            conn.execute(query, params)
    except error:
        return
    raise AssertionError("Unauthorized statement unexpectedly succeeded")


def check_runtime_role(db, env):
    if db.info.server_version >= 160000:
        membership = db.execute("""
            SELECT m.inherit_option, m.set_option, m.admin_option
            FROM pg_catalog.pg_auth_members m
            JOIN pg_catalog.pg_roles member ON member.oid = m.member
            JOIN pg_catalog.pg_roles granted ON granted.oid = m.roleid
            WHERE member.rolname = %s AND granted.rolname = 'vitanex_simulation'
        """, (LOGIN,)).fetchall()
        assert membership == [{"inherit_option": False, "set_option": True, "admin_option": False}], membership
    with local_connection(env) as conn:
        assert scalar(conn, "SELECT current_user") == LOGIN
        assert_denied(conn, psycopg.errors.InsufficientPrivilege,
                      "SELECT enabled FROM simulation.execution_control")
        conn.execute("SET LOCAL ROLE vitanex_simulation")
        assert scalar(conn, "SELECT current_user") == "vitanex_simulation"
        assert scalar(conn, "SELECT session_user") == LOGIN
        assert scalar(conn, "SELECT NOT rolbypassrls AND NOT rolsuper FROM pg_roles WHERE rolname = current_user")
        assert_denied(conn, psycopg.errors.InsufficientPrivilege, "SET LOCAL ROLE vitanex_service")
        assert_denied(conn, psycopg.errors.InsufficientPrivilege, "SET LOCAL ROLE vitanex_api")
        conn.commit()
        assert scalar(conn, "SELECT current_user") == LOGIN
    print("PASS dedicated role membership, transaction-local SET ROLE and privilege boundaries", flush=True)


def seed(db):
    db.execute("SET TIME ZONE 'UTC'")
    db.execute("""
        INSERT INTO public.clinician (clinician_id, first_name, last_name, email)
        OVERRIDING SYSTEM VALUE VALUES
            (34, 'Fixture', 'Scope', 'scope@example.test'),
            (35, 'Fixture', 'Other', 'other@example.test')
    """)
    db.execute("""
        INSERT INTO public.patient (patient_id, clinician_id, first_name, last_name, date_of_birth, email)
        OVERRIDING SYSTEM VALUE SELECT patient_id, clinician_id, 'Fixture', 'Patient',
            DATE '1990-01-01', patient_id || '@example.test'
        FROM (VALUES (274,34), (275,34), (276,35), (277,34), (278,34)) ids(patient_id, clinician_id)
    """)
    plans = {}
    for patient in range(274, 279):
        plans[patient] = scalar(db, """
            INSERT INTO public.monitoring_plan (patient_id, clinician_id, plan_name, start_date, end_date)
            SELECT patient_id, clinician_id, 'Fixture plan', CURRENT_DATE - 30,
                   CASE WHEN patient_id = 277 THEN CURRENT_DATE - 1 ELSE CURRENT_DATE + 5 END
            FROM public.patient WHERE patient_id = %s RETURNING plan_id
        """, (patient,))
    devices = {}
    for label, kind, status in (
        ("eligible", "PULSE_OXIMETER", "LOW_BATTERY"),
        ("offline", "THERMOMETER", "DISCONNECTED"),
        ("incompatible", "CGM", "CONNECTED"),
    ):
        devices[label] = scalar(db, """
            INSERT INTO public.device (patient_id, device_type, device_name, device_identifier, current_status)
            VALUES (275, %s, 'Fixture device', %s, %s) RETURNING device_id
        """, (kind, label, status))
    for vital in range(1, 10):
        patient = 275 if vital == 3 else 274
        frequency = "INTERVAL" if vital == 2 else "SPECIFIC_DAYS" if vital in (6, 9) else "DAILY"
        db.execute("""
            INSERT INTO public.monitoring_schedule
                (plan_id, vital_type_id, frequency_type, scheduled_time, days_of_week,
                 interval_minutes, grace_period_minutes, expected_source, device_id, effective_from)
            VALUES (%s, %s, %s, %s, %s, %s, 5, %s, %s, now() - interval '3 hours')
        """, (
            plans[patient], vital, frequency, None if vital == 2 else "08:00",
            [1, 3, 5, 7] if frequency == "SPECIFIC_DAYS" else None,
            60 if frequency == "INTERVAL" else None, "DEVICE" if vital == 3 else "MANUAL",
            devices["eligible"] if vital == 3 else None,
        ))
    for vital, label in ((5, "offline"), (7, "incompatible")):
        db.execute("""
            INSERT INTO public.monitoring_schedule
                (plan_id, vital_type_id, frequency_type, interval_minutes, expected_source, device_id, effective_from)
            VALUES (%s, %s, 'INTERVAL', 60, 'DEVICE', %s, now() - interval '3 hours')
        """, (plans[275], vital, devices[label]))
    excluded = {}
    for patient in (276, 277, 278):
        excluded[patient] = scalar(db, """
            INSERT INTO public.monitoring_schedule
                (plan_id, vital_type_id, frequency_type, interval_minutes, expected_source, schedule_status, effective_from)
            VALUES (%s, 2, 'INTERVAL', 60, 'MANUAL', %s, now() - interval '3 hours')
            RETURNING schedule_id
        """, (plans[patient], "PAUSED" if patient == 278 else "ACTIVE"))
    application_reading = scalar(db, """
        INSERT INTO public.vital_reading
            (patient_id, vital_type_id, numeric_value, source, recorded_at, received_at)
        VALUES (274, 2, 75, 'MANUAL', date_trunc('hour', now()) - interval '1 hour', now())
        RETURNING reading_id
    """)
    db.execute("""
        INSERT INTO public.vital_reading
            (patient_id, vital_type_id, numeric_value, source, recorded_at, received_at)
        VALUES (276, 2, 75, 'MANUAL', now(), now())
    """)
    pending = scalar(db, """
        INSERT INTO public.notification
            (patient_id, recipient_patient_id, notification_type, title, message)
        VALUES (276, 276, 'UPCOMING_READING', 'Fixture reminder', 'Fixture reminder')
        RETURNING notification_id
    """)
    return plans, excluded, application_reading, pending


def register_fixture_patient(db):
    with db.transaction():
        db.execute("UPDATE public.clinician SET account_status = 'INACTIVE' WHERE clinician_id = 35")
        db.execute("SET LOCAL ROLE vitanex_auth")
        patient = db.execute("""
            SELECT * FROM public.register_vitanex_patient(
                'Fixture', 'Registration', DATE '1990-01-01', 'registration@example.test',
                NULL, '$argon2id$integration-fixture'
            )
        """).fetchone()
        db.execute("RESET ROLE")
        db.execute("UPDATE public.clinician SET account_status = 'ACTIVE' WHERE clinician_id = 35")
    assert patient["assigned_clinician_id"] == 34
    patient_id = patient["registered_patient_id"]
    plan_id = scalar(db, """
        INSERT INTO public.monitoring_plan (patient_id, clinician_id, plan_name, start_date)
        VALUES (%s, 34, 'Registration fixture plan', CURRENT_DATE - 3) RETURNING plan_id
    """, (patient_id,))
    schedule_id = scalar(db, """
        INSERT INTO public.monitoring_schedule
            (plan_id, vital_type_id, frequency_type, interval_minutes, expected_source, effective_from)
        VALUES (%s, 2, 'INTERVAL', 60, 'MANUAL', now() - interval '3 hours') RETURNING schedule_id
    """, (plan_id,))
    db.execute("""
        INSERT INTO public.alert_rule (plan_id, vital_type_id, rule_type, low_limit, severity)
        VALUES (%s, 2, 'THRESHOLD', 1000, 'HIGH')
    """, (plan_id,))
    db.execute("""
        INSERT INTO public.vital_reading
            (patient_id, vital_type_id, numeric_value, source, recorded_at, received_at)
        VALUES (%s, 2, 75, 'MANUAL', now(), now())
    """, (patient_id,))
    return patient_id, plan_id, schedule_id


def run_checks(db, env):
    plans, excluded, application_reading, pending = seed(db)
    origin_size = scalar(db, "SELECT pg_total_relation_size('simulation.reading_origin')")
    database_size = scalar(db, "SELECT pg_database_size(current_database())")

    def run(mode, dry_run=False):
        code, summary = execute(mode, dry_run, env)
        assert code == 0, summary
        return summary

    def count_origins():
        return scalar(db, "SELECT count(*) FROM simulation.reading_origin")

    assert scalar(db, "SELECT count(*) FROM simulation.approved_patient") == 0
    assert not scalar(db, "SELECT enabled FROM simulation.execution_control")
    assert run("initial-refresh", True)["eligible_patients"] == 0
    db.execute("INSERT INTO simulation.approved_patient (patient_id) VALUES (274), (275), (277), (278)")
    newcomer, newcomer_plan, newcomer_schedule = register_fixture_patient(db)

    dry = run("initial-refresh", True)
    assert not dry["database_execution_enabled"]
    assert dry["eligible_patients"] == 2 and dry["eligible_schedules"] == 11, dry
    assert dry["existing_readings_skipped"] >= 1 and dry["ineligible_device_slots_skipped"] >= 1, dry
    assert dry["proposed_readings"] > 0 and count_origins() == 0
    assert scalar(db, "SELECT initial_end IS NULL FROM simulation.checkpoint")
    print("PASS dry run, dynamic scope, date/status exclusions and device eligibility", flush=True)

    code, disabled = execute("initial-refresh", False, env)
    assert code == 3 and disabled["reason"] == "database_execution_disabled", disabled
    with local_connection(env) as conn:
        conn.execute("SET LOCAL ROLE vitanex_simulation")
        for query in (
            "SELECT * FROM simulation.insert_reading(1, date_trunc('hour', now()), true, '{}'::jsonb)",
            "SELECT * FROM simulation.process_occurrences('[]', now() - interval '1 hour', now())",
            "SELECT * FROM simulation.record_alert(1, 1, 'THRESHOLD', 100, NULL, '{}')",
            "SELECT simulation.finish_batch(true, now())",
        ):
            assert_denied(conn, psycopg.errors.ObjectNotInPrerequisiteState, query)
        assert_denied(conn, psycopg.errors.InsufficientPrivilege,
                      "UPDATE simulation.execution_control SET enabled = true")
        assert_denied(conn, psycopg.errors.InsufficientPrivilege,
                      "INSERT INTO simulation.approved_patient VALUES (%s)", (newcomer,))
    assert count_origins() == 0
    assert scalar(db, "SELECT initial_end IS NULL FROM simulation.checkpoint")
    db.execute("UPDATE simulation.execution_control SET enabled = true")
    print("PASS database write switch blocks all write entry points and permits dry runs", flush=True)

    with local_connection(env) as conn:
        conn.execute("SET LOCAL ROLE vitanex_simulation")
        assert scalar(conn, "SELECT count(*) FROM public.vital_reading WHERE patient_id = 276") == 0
        assert scalar(conn, "SELECT count(*) FROM public.vital_reading WHERE patient_id = %s", (newcomer,)) == 0
        assert scalar(conn, "SELECT count(*) FROM simulation.eligible_rule WHERE plan_id = %s", (newcomer_plan,)) == 0
        for query, params, expected in (
            ("INSERT INTO public.vital_reading DEFAULT VALUES", (), psycopg.errors.InsufficientPrivilege),
            ("UPDATE public.notification SET status = 'SENT'", (), psycopg.errors.InsufficientPrivilege),
            ("SELECT * FROM simulation.insert_reading(%s, date_trunc('hour', now()), true, '{}'::jsonb)",
             (excluded[276],), psycopg.errors.NoDataFound),
            ("SELECT * FROM simulation.insert_reading(%s, date_trunc('hour', now()), true, '{}'::jsonb)",
             (newcomer_schedule,), psycopg.errors.NoDataFound),
            ("""SELECT * FROM simulation.process_occurrences(
                    jsonb_build_array(jsonb_build_object('schedule_id', %s::bigint, 'due_at', date_trunc('hour', now()))),
                    now() - interval '2 hours', now())""",
             (newcomer_schedule,), psycopg.errors.RaiseException),
        ):
            assert_denied(conn, expected, query, params)
        conn.execute("SELECT pg_advisory_xact_lock(72631, 3)")
        assert run("initial-refresh")["reason"] == "overlapping_execution"
    print("PASS database authorization and overlap protection", flush=True)

    code, blocked = execute("initial-refresh", False, env, storage_provider=lambda _: None)
    assert code == 3 and blocked["reason"] == "storage_metric_unavailable_or_invalid"
    assert count_origins() == 0

    initial = run("initial-refresh")
    assert initial["inserted_readings"] == dry["proposed_readings"], initial
    assert initial["alerts_created_or_updated"] == 0
    assert scalar(db, "SELECT count(*) FROM public.alert") == 0
    assert scalar(db, "SELECT count(*) FROM simulation.reading_origin WHERE schedule_id = %s",
                  (newcomer_schedule,)) == 0
    assert scalar(db, "SELECT count(*) FROM public.scheduled_reading_occurrence WHERE schedule_id = %s",
                  (newcomer_schedule,)) == 0
    assert scalar(db, """
        SELECT count(DISTINCT r.vital_type_id)
        FROM simulation.reading_origin o JOIN public.vital_reading r USING (reading_id)
    """) == 9
    assert not scalar(db, """
        SELECT EXISTS (
            SELECT FROM simulation.reading_origin origin
            JOIN public.vital_reading reading USING (reading_id)
            CROSS JOIN simulation.checkpoint c
            WHERE reading.recorded_at < c.initial_end - interval '7 days'
               OR reading.recorded_at >= c.initial_end OR reading.received_at < c.initial_end
               OR reading.patient_id NOT IN (274, 275)
        )
    """)
    assert not scalar(db, """
        SELECT EXISTS (
            SELECT FROM public.scheduled_reading_occurrence o JOIN public.monitoring_schedule s USING (schedule_id)
            WHERE o.due_at < s.effective_from
        )
    """)
    assert not scalar(db, "SELECT EXISTS (SELECT FROM simulation.reading_origin WHERE reading_id = %s)",
                      (application_reading,))
    assert scalar(db, "SELECT numeric_value FROM public.vital_reading WHERE reading_id = %s",
                  (application_reading,)) == 75
    assert run("initial-refresh")["reason"] == "initial_refresh_already_completed"
    with local_connection(env) as conn:
        conn.execute("SET LOCAL ROLE vitanex_simulation")
        slot = db.execute("SELECT schedule_id, due_at FROM simulation.reading_origin "
                          "ORDER BY due_at DESC LIMIT 1").fetchone()
        assert scalar(conn, "SELECT status FROM simulation.insert_reading(%s, %s, false, '{}'::jsonb)",
                      (slot["schedule_id"], slot["due_at"])) == "duplicate"
    print("PASS seven-day window, all nine vital types, provenance, receipt timestamps and repeated initial run", flush=True)

    # Add two upcoming slots for one current rule. A second match must
    # reuse the alert and notifications even across a recovered retry.
    rule = scalar(db, """
        INSERT INTO public.alert_rule (plan_id, vital_type_id, rule_type, low_limit, severity)
        VALUES (%s, 2, 'THRESHOLD', 1000, 'HIGH') RETURNING rule_id
    """, (plans[274],))
    due = datetime.now(UTC) + timedelta(seconds=2)
    for lag in (0, 1):
        db.execute("""
            INSERT INTO public.monitoring_schedule
                (plan_id, vital_type_id, frequency_type, scheduled_time, expected_source, effective_from, grace_period_minutes)
            VALUES (%s, 2, 'DAILY', %s, 'MANUAL', now() - interval '1 hour', 0)
        """, (plans[274], (due + timedelta(seconds=lag)).time()))
    overlap = {}
    for name, offset in (("later", 1), ("earlier", 0)):
        overlap[name] = scalar(db, """
            INSERT INTO public.monitoring_schedule
                (plan_id, vital_type_id, frequency_type, scheduled_time, expected_source, effective_from)
            VALUES (%s, 4, 'DAILY', %s, 'MANUAL', now() - interval '1 hour')
            RETURNING schedule_id
        """, (plans[275], (due + timedelta(seconds=offset)).time()))
    sleep(3.2)
    ordinary = scalar(db, """
        INSERT INTO public.vital_reading
            (patient_id, vital_type_id, numeric_value, source, recorded_at, received_at)
        VALUES (275, 4, 100, 'MANUAL', %s, clock_timestamp()) RETURNING reading_id
    """, (due + timedelta(seconds=1),))
    before = count_origins()
    checkpoint = scalar(db, "SELECT incremental_end FROM simulation.checkpoint")
    with patch("backend.services.simulation.evaluate_clinical_readings", side_effect=RuntimeError):
        code, summary = execute("incremental", False, env)
        assert code == 1 and summary["inserted_readings"] == 0, summary
    assert count_origins() == before
    assert scalar(db, "SELECT incremental_end FROM simulation.checkpoint") == checkpoint

    current = run("incremental")
    assert current["evidence_created"] >= 2, current
    assert current["notifications_generated"] == 2
    assert current["notifications_dispatched"] == 2
    assert scalar(db, "SELECT count(*) FROM public.alert WHERE primary_rule_id = %s", (rule,)) == 1
    assert scalar(db, "SELECT status FROM public.notification WHERE notification_id = %s", (pending,)) == "PENDING"
    assert run("incremental")["notifications_dispatched"] == 0
    assert scalar(db, "SELECT schedule_id FROM public.scheduled_reading_occurrence WHERE matched_reading_id = %s",
                  (ordinary,)) == overlap["earlier"]
    assert scalar(db, "SELECT status FROM public.scheduled_reading_occurrence WHERE schedule_id = %s",
                  (overlap["later"],)) == "PENDING"
    print("PASS interruption recovery, incremental alerts, notification scope and global matching order", flush=True)

    # Patient 275 stays on the allowlist and has a valid plan after reassignment.
    with db.transaction():
        db.execute("UPDATE public.patient SET clinician_id = 35 WHERE patient_id = 275")
        db.execute("UPDATE public.monitoring_plan SET clinician_id = 35 WHERE plan_id = %s", (plans[275],))
    assert run("incremental", True)["eligible_patients"] == 1
    with local_connection(env) as conn:
        conn.execute("SET LOCAL ROLE vitanex_simulation")
        assert scalar(conn, "SELECT count(*) FROM public.vital_reading WHERE patient_id = 275") == 0
        assert_denied(conn, psycopg.errors.NoDataFound,
                      "SELECT * FROM simulation.insert_reading(%s, %s, false, '{}'::jsonb)",
                      (overlap["later"], due + timedelta(seconds=1)))
    print("PASS registration without approval and reassignment outside approved scope", flush=True)

    with local_connection(env) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        conn.execute("SET LOCAL ROLE vitanex_simulation")
        assert scalar(conn, "SELECT enabled FROM simulation.execution_control")
        db.execute("UPDATE simulation.execution_control SET enabled = false")
        assert_denied(conn, psycopg.errors.SerializationFailure,
                      "SELECT simulation.finish_batch(false, clock_timestamp())")
    print("PASS stale transaction cannot bypass database disable", flush=True)

    print({
        "database_growth_bytes": scalar(db, "SELECT pg_database_size(current_database())") - database_size,
        "provenance_growth_bytes": scalar(db, "SELECT pg_total_relation_size('simulation.reading_origin')") - origin_size,
        "synthetic_rows": count_origins(),
    }, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true", required=True)
    copies = parser.add_mutually_exclusive_group()
    copies.add_argument("--review-copy", action="store_true", help="Use a second named local test database and port.")
    copies.add_argument("--allowlist-copy", action="store_true", help="Use the isolated allowlist test database and port.")
    copies.add_argument("--pg18", action="store_true", help="Use PostgreSQL 18.7 and pull its pinned image if absent.")
    args = parser.parse_args()
    suffix, port_offset = ("allowlist", 2) if args.allowlist_copy else ("review", 1) if args.review_copy else ("", 0)
    container = f"{CONTAINER}-{suffix}" if suffix else CONTAINER
    database = f"{DATABASE}_{suffix}" if suffix else DATABASE
    port = PORT + port_offset
    image, expected_version, pull_policy = "postgres:14.8", 140008, "never"
    if args.pg18:
        container = database = "vitanex_simulation_test_pg18"
        port = 55441
        image, expected_version, pull_policy = "postgres:18.7", 180007, "missing"
    admin_password = secrets.token_urlsafe(32)
    login_password = secrets.token_urlsafe(32)
    create_container(admin_password, container, database, port, image, pull_policy)
    print(f"Created {container}. Database {database} is retained on loopback port {port}.", flush=True)
    with connect_admin(admin_password, database, port) as db:
        setup(db, login_password, database, expected_version)
        env = {
            "SIMULATION_DB_HOST": HOST, "SIMULATION_DB_PORT": str(port),
            "SIMULATION_DB_NAME": database, "SIMULATION_DB_USER": LOGIN,
            "SIMULATION_DB_PASSWORD": login_password, "SIMULATION_ENABLED": "true",
            "SIMULATION_END_DATE": (datetime.now(UTC).date() + timedelta(days=1)).isoformat(),
        }
        check_runtime_role(db, env)
        run_checks(db, env)


if __name__ == "__main__":
    main()
