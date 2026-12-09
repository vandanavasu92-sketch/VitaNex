"""Create a dedicated PostgreSQL 18.7 fixture for final notification release checks."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
import subprocess
from time import monotonic, sleep

from psycopg import sql

os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from integration_support import ROOT, Suite
from phase4_full_integration_test import run as check_api
from run_simulation_integration import (
    LOGIN, check_runtime_role, connect_admin, create_container, run_checks, scalar, setup,
)
from run_upcoming_notification_integration import add_occurrence
from test_notification_security import run as check_notification_security

CONTAINER = "vitanex_notification_test_pg18"
SECURITY_DB = "vitanex_integration_test_notification_pg18"
PORT = 55443
VERSION = 180007


def setup_security_database(admin, admin_password, api_password):
    admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(SECURITY_DB)))
    socket_path = Path.home() / ".docker" / "run" / "docker.sock"
    if not socket_path.is_socket():
        socket_path = Path("/var/run/docker.sock")
    docker = ["docker", "--host", f"unix://{socket_path}"]
    subprocess.run([*docker, "cp", str(ROOT / "database"), f"{CONTAINER}:/tmp/vitanex-schema"], check=True)
    subprocess.run([
        *docker, "exec", CONTAINER, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
        "-d", SECURITY_DB, "-f", "/tmp/vitanex-schema/setup_database.sql",
    ], check=True, stdout=subprocess.DEVNULL)
    admin.execute(sql.SQL("ALTER ROLE vitanex_api PASSWORD {}").format(sql.Literal(api_password)))
    with connect_admin(admin_password, SECURITY_DB, PORT) as db:
        assert db.info.server_version == VERSION
        assert scalar(db, "SELECT count(*) FROM pg_tables WHERE schemaname='public'") == 22
        assert scalar(db, "SELECT count(*) FROM public.notification") == 0
        assert scalar(db, """SELECT tgenabled = 'O' FROM pg_trigger
            WHERE tgrelid='public.notification'::regclass AND tgname='trg_notification_upcoming_occurrence'""")
        assert scalar(db, """SELECT indisunique AND indisvalid FROM pg_index
            WHERE indexrelid='public.ux_notification_occurrence'::regclass""")
    print("PASS complete fresh psql setup, 22 public tables, notification trigger and unique index", flush=True)


def check_concurrent_reminder(admin, admin_password, suite):
    occurrence = add_occurrence(admin, suite.plan, 2)
    query = """INSERT INTO public.notification
        (patient_id, recipient_patient_id, notification_type, occurrence_id, title, message)
        VALUES (%s,%s,'UPCOMING_READING',%s,'Fixture reminder','Fixture message')
        ON CONFLICT DO NOTHING RETURNING notification_id"""
    args = (suite.p1, suite.p1, occurrence)
    with (
        connect_admin(admin_password, SECURITY_DB, PORT) as first,
        connect_admin(admin_password, SECURITY_DB, PORT) as second,
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        second.execute("SET statement_timeout = '10s'")
        with first.transaction():
            first.execute("SET LOCAL ROLE vitanex_service")
            assert first.execute(query, args).fetchone()
            second_pid = second.info.backend_pid

            def competing_insert():
                with second.transaction():
                    second.execute("SET LOCAL ROLE vitanex_service")
                    return second.execute(query, args).fetchone()

            result = executor.submit(competing_insert)
            deadline = monotonic() + 5
            while first.info.backend_pid not in scalar(admin, "SELECT pg_blocking_pids(%s)", (second_pid,)):
                assert not result.done() and monotonic() < deadline, "Competing reminder did not block"
                sleep(0.02)
        assert result.result(timeout=10) is None
    assert scalar(admin, """SELECT count(*) FROM public.notification
        WHERE occurrence_id=%s AND notification_type='UPCOMING_READING'""", (occurrence,)) == 1
    print("PASS concurrent restricted-role inserts waited on separate transactions and committed one reminder", flush=True)


def run_security_checks(admin_password, api_password):
    os.environ.update({
        "DB_HOST": "127.0.0.1", "DB_PORT": str(PORT), "DB_NAME": SECURITY_DB,
        "DB_API_USER": "vitanex_api", "DB_API_PASSWORD": api_password, "JWT_SECRET_KEY": secrets.token_urlsafe(32),
        "JWT_EXPIRE_MINUTES": "30", "JWT_ALGORITHM": "HS256",
        "VITANEX_LOCAL_EMAIL_CHANGE_DEMO": "false", "VITANEX_RATE_LIMIT_ENABLED": "false",
    })
    from fastapi.testclient import TestClient
    from backend.db.connection import get_api_connection
    from backend.main import app

    with get_api_connection() as api:
        assert scalar(api, "SELECT current_database()") == SECURITY_DB
        assert scalar(api, "SELECT NOT rolsuper AND NOT rolbypassrls FROM pg_roles WHERE rolname=current_user")
    with connect_admin(admin_password, SECURITY_DB, PORT) as db, TestClient(app, client=('127.0.0.1', 50000)) as client:
        suite = Suite(db, client)
        check_api(suite)
        check_notification_security(suite)
        suite.step("Concurrent upcoming reminder generation", lambda: check_concurrent_reminder(db, admin_password, suite))
        print(f"PASS {len(suite.results)}/{len(suite.results)} security and API check groups", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true", required=True,
                        help="Create one new container and two databases. Retain them for inspection.")
    parser.parse_args()
    admin_password = secrets.token_urlsafe(32)
    sim_password = secrets.token_urlsafe(32)
    api_password = secrets.token_urlsafe(32)
    create_container(admin_password, CONTAINER, CONTAINER, PORT, "postgres:18.7", "never")
    print(f"Created {CONTAINER} on loopback port {PORT}. Both databases are retained.", flush=True)
    with connect_admin(admin_password, CONTAINER, PORT) as admin:
        setup(admin, sim_password, CONTAINER, VERSION)
        setup_security_database(admin, admin_password, api_password)
        env = {
            "SIMULATION_DB_HOST": "127.0.0.1", "SIMULATION_DB_PORT": str(PORT),
            "SIMULATION_DB_NAME": CONTAINER, "SIMULATION_DB_USER": LOGIN,
            "SIMULATION_DB_PASSWORD": sim_password, "SIMULATION_ENABLED": "true",
            "SIMULATION_END_DATE": (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat(),
        }
        check_runtime_role(admin, env)
        run_checks(admin, env)
    run_security_checks(admin_password, api_password)


if __name__ == "__main__":
    main()
