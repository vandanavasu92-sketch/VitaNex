"""Exercise both isolated loopback PostgreSQL fixtures and the real FastAPI routes."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
from statistics import median
import subprocess
from time import monotonic, sleep
from unittest.mock import patch

import psycopg
from psycopg import errors, sql
from psycopg.rows import dict_row

os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from integration_support import ROOT, Suite

CONTAINER = "vitanex_notification_test_pg18"
PORT = 55443
FRESH = "vitanex_patient_eval_fresh"
UPGRADE = "vitanex_patient_eval_upgrade"
API = "vitanex_patient_eval_fixture_api"
EVALUATOR = "vitanex_reading_evaluator_login"
API_PASSWORD = secrets.token_urlsafe(32)
EVALUATOR_PASSWORD = secrets.token_urlsafe(32)


def admin(database):
    assert database in {FRESH, UPGRADE}
    binding = subprocess.check_output(["docker", "port", CONTAINER, "5432/tcp"], text=True).strip()
    assert binding == f"127.0.0.1:{PORT}", "Expected the dedicated loopback-only test container"
    password = subprocess.check_output(
        ["docker", "exec", CONTAINER, "printenv", "POSTGRES_PASSWORD"], text=True
    ).strip()
    return psycopg.connect(
        host="127.0.0.1", hostaddr="127.0.0.1", port=PORT, dbname=database, user="postgres",
        password=password, connect_timeout=3, autocommit=True, row_factory=dict_row,
    )


def provision(db):
    for login, password, groups in (
        (API, API_PASSWORD, ("vitanex_auth", "vitanex_patient", "vitanex_clinician")),
        (EVALUATOR, EVALUATOR_PASSWORD, ("vitanex_reading_evaluator",)),
    ):
        identifier = sql.Identifier(login)
        if not db.execute("SELECT EXISTS(SELECT FROM pg_roles WHERE rolname=%s) AS found", (login,)).fetchone()["found"]:
            db.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT NOBYPASSRLS").format(identifier))
        db.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(identifier, sql.Literal(password)))
        for group in groups:
            db.execute(sql.SQL("GRANT {} TO {} WITH INHERIT FALSE, SET TRUE, ADMIN FALSE")
                       .format(sql.Identifier(group), identifier))


def configure(database):
    assert database in {FRESH, UPGRADE}
    os.environ.update({
        "DB_HOST": "127.0.0.1", "DB_PORT": str(PORT), "DB_NAME": database, "DB_API_USER": API,
        "DB_API_PASSWORD": API_PASSWORD, "READING_EVALUATION_DB_PASSWORD": EVALUATOR_PASSWORD,
        "READING_EVALUATION_ENABLED": "false", "JWT_SECRET_KEY": secrets.token_urlsafe(32),
        "JWT_ALGORITHM": "HS256", "JWT_EXPIRE_MINUTES": "30", "VITANEX_RATE_LIMIT_ENABLED": "false",
        "VITANEX_LOCAL_EMAIL_CHANGE_DEMO": "false",
    })


def seed(suite):
    suite.fixture()
    suite.monitoring()
    suite.device = suite.one("""
        INSERT INTO device(patient_id,device_type,device_name,device_identifier,current_status)
        VALUES (%s,'BP_MONITOR','Fixture BP monitor','fixture-bp-monitor','CONNECTED') RETURNING device_id
    """, (suite.p1,))["device_id"]
    suite.rule = suite.one("""
        INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,measured_component,low_limit,high_limit,severity)
        VALUES (%s,1,'THRESHOLD','SYSTOLIC',55,180,'HIGH') RETURNING rule_id
    """, (suite.plan,))["rule_id"]


def bp(suite, systolic, diastolic, *, age=0, device=None, token=None):
    return suite.call("POST", "/patients/me/vitals", token or suite.pt1, 201, json={
        "vital_type_id": 1, "source": "MANUAL" if device is None else "DEVICE",
        "recorded_at": (datetime.now(timezone.utc) - timedelta(minutes=age)).isoformat(),
        "device_id": device, "blood_pressure": {"systolic": systolic, "diastolic": diastolic},
        "contexts": [
            {"context_type": "POSTURE", "context_value": "SEATED"},
            {"context_type": "ACTIVITY_STATE", "context_value": "RESTING"},
            {"context_type": "MEASUREMENT_ATTEMPT", "context_value": "INITIAL"},
        ],
    })


def job(suite, reading_id):
    return suite.one("SELECT completed_at, attempts FROM reading_evaluation.job WHERE reading_id=%s", (reading_id,))


def benchmark(suite, label):
    samples = []
    for _ in range(16):
        start = monotonic()
        outcome = bp(suite, 120, 80)
        samples.append((monotonic() - start) * 1000)
        if label == "after":
            assert outcome["evaluation_status"] == "completed"
    samples = sorted(samples[1:])
    print(f"LATENCY {label}: n={len(samples)}, median={median(samples):.2f} ms, max={samples[-1]:.2f} ms")


def check_thresholds(suite):
    for systolic, diastolic in ((120, 80), (180, 90), (55, 40)):
        outcome = bp(suite, systolic, diastolic)
        rid = outcome["reading_id"]
        assert outcome["evaluation_status"] == "completed" and job(suite, rid)["completed_at"]
        assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s", (rid,)) == 0
    high = bp(suite, 185, 95, age=3)
    rid = high["reading_id"]
    assert high["evaluation_status"] == "completed"
    a = suite.one("SELECT * FROM alert WHERE patient_id=%s AND primary_rule_id=%s", (suite.p1, suite.rule))
    assert a and a["triggered_at"] == a["last_triggered_at"] and a["status"] == "NEW"
    suite.alert_id, suite.first_trigger = a["alert_id"], a["triggered_at"]
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s", (rid,)) == 1
    notifications = suite.rows("""
        SELECT recipient_patient_id, recipient_clinician_id,status,sent_at
        FROM notification WHERE alert_id=%s ORDER BY recipient_clinician_id NULLS FIRST
    """, (suite.alert_id,))
    assert [(n["recipient_patient_id"], n["recipient_clinician_id"]) for n in notifications] == [
        (suite.p1, None), (None, suite.cid),
    ]
    assert all(n["status"] == "SENT" and n["sent_at"] is not None for n in notifications)
    suite.call("POST", f"/alerts/{suite.alert_id}/status", suite.ct, 201, json={"new_status": "ACKNOWLEDGED"})
    high_device = bp(suite, 200, 100, age=1, device=suite.device)
    assert high_device["evaluation_status"] == "completed"
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s", (high_device["reading_id"],)) == 1
    assert suite.count("""
        SELECT count(*) AS n FROM device_status_history WHERE device_id=%s AND event_type='SYNC_SUCCESS'
    """, (suite.device,)) == 1
    assert suite.one("SELECT last_sync_at FROM device WHERE device_id=%s", (suite.device,))["last_sync_at"]
    refreshed = suite.one("SELECT * FROM alert WHERE alert_id=%s", (suite.alert_id,))
    assert refreshed["triggered_at"] == suite.first_trigger and refreshed["status"] == "ACKNOWLEDGED"
    assert refreshed["last_triggered_at"] > suite.first_trigger
    old_low = bp(suite, 54, 40, age=10)
    assert old_low["evaluation_status"] == "completed"
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s", (old_low["reading_id"],)) == 1
    assert suite.one("SELECT last_triggered_at FROM alert WHERE alert_id=%s", (suite.alert_id,))[
        "last_triggered_at"] == refreshed["last_triggered_at"]
    assert suite.count("SELECT count(*) AS n FROM notification WHERE alert_id=%s", (suite.alert_id,)) == 2
    assert suite.count("SELECT count(*) AS n FROM alert_status_history WHERE alert_id=%s", (suite.alert_id,)) == 2
    suite.call("GET", f"/alerts/{suite.alert_id}", suite.ct)
    suite.call("GET", f"/alerts/{suite.alert_id}", suite.other_ct, 404)
    suite.call("GET", f"/patients/me/vitals/{rid}", suite.pt2, 404)


def check_retry(suite, evaluator):
    with patch.object(evaluator, "connect", side_effect=ConnectionError):
        result = bp(suite, 185, 95)
    rid = result["reading_id"]
    assert result["evaluation_status"] == "pending" and job(suite, rid)["completed_at"] is None
    assert suite.count("SELECT count(*) AS n FROM blood_pressure_detail WHERE reading_id=%s", (rid,)) == 1
    assert suite.count("SELECT count(*) AS n FROM reading_context WHERE reading_id=%s", (rid,)) == 3
    with ThreadPoolExecutor(2) as executor:
        outcomes = list(executor.map(evaluator.process_one, [rid, rid]))
    assert sorted(outcomes) == ["completed", "idle"] and evaluator.process_one(rid) == "idle"
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s", (rid,)) == 1

    second_rule = suite.one("""
        INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,measured_component,low_limit,high_limit,severity)
        VALUES (%s,1,'THRESHOLD','DIASTOLIC',40,90,'MEDIUM') RETURNING rule_id
    """, (suite.plan,))["rule_id"]
    evaluate_rule = evaluator._evaluate_rule

    def fail_second(cur, reading, rule):
        if rule["rule_id"] == second_rule:
            raise RuntimeError("Injected evaluator failure")
        return evaluate_rule(cur, reading, rule)

    with patch.object(evaluator, "_evaluate_rule", side_effect=fail_second):
        result = bp(suite, 200, 100)
    rid = result["reading_id"]
    assert result["evaluation_status"] == "pending" and job(suite, rid)["attempts"] == 1
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s", (rid,)) == 0
    assert suite.count("SELECT count(*) AS n FROM alert WHERE primary_rule_id=%s", (second_rule,)) == 0
    suite.db.execute("UPDATE reading_evaluation.job SET ready_at=now() WHERE reading_id=%s", (rid,))
    return rid


def check_security(suite, evaluator):
    from backend.db.connection import get_api_connection

    oid = suite.one("""
        SELECT 'reading_evaluation.publish(bigint,text,numeric,numeric,jsonb)'::regprocedure::oid AS oid
    """)["oid"]
    with get_api_connection() as api, api.transaction(force_rollback=True):
        api.execute("SET LOCAL ROLE vitanex_patient")
        assert not api.execute(
            "SELECT has_function_privilege(current_user,%s::oid,'EXECUTE') AS has", (oid,)
        ).fetchone()["has"]
        try:
            api.execute("SELECT reading_evaluation.claim(NULL)")
        except errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("Patient could claim evaluator jobs")
    with evaluator.connect() as conn, conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL ROLE vitanex_reading_evaluator")
        assert conn.execute("""
            SELECT NOT rolbypassrls AND NOT rolsuper AS safe FROM pg_roles WHERE rolname=current_user
        """).fetchone()["safe"]
        assert not conn.execute("SELECT reading_id FROM vital_reading LIMIT 1").fetchall()
        assert not conn.execute("""
            SELECT has_table_privilege(current_user,'public.alert','INSERT,UPDATE,DELETE') AS has
        """).fetchone()["has"]
        attempt = conn.execute("SELECT * FROM reading_evaluation.claim(%s)", (suite.pending_id,)).fetchone()
        assert attempt and attempt["patient_id"] == suite.p1
        assert conn.execute("SELECT 1 FROM vital_reading WHERE patient_id=%s LIMIT 1", (suite.p1,)).fetchone()
        assert not conn.execute("SELECT 1 FROM vital_reading WHERE patient_id=%s LIMIT 1", (suite.p2,)).fetchone()
    try:
        with evaluator.connect() as conn:
            conn.execute("SET LOCAL ROLE vitanex_reading_evaluator")
            assert conn.execute("SELECT * FROM reading_evaluation.claim(%s)", (suite.pending_id,)).fetchone()
    except errors.RaiseException:
        assert job(suite, suite.pending_id)["completed_at"] is None
    else:
        raise AssertionError("An abandoned evaluator claim committed")
    assert suite.count("""
        SELECT count(*) AS n FROM pg_proc p JOIN pg_namespace n ON p.pronamespace=n.oid
        WHERE n.nspname='reading_evaluation'
          AND (NOT p.prosecdef OR NOT ('search_path=pg_catalog, pg_temp' = ANY(p.proconfig))
               OR pg_get_userbyid(p.proowner) <> current_user
               OR EXISTS (SELECT FROM aclexplode(coalesce(p.proacl, acldefault('f',p.proowner))) acl
                          WHERE acl.grantee=0 AND acl.privilege_type='EXECUTE'))
    """) == 0


def install_upgrade(db):
    with db.cursor() as cur:
        cur.execute((ROOT / "database/migrations/patient_reading_evaluation.sql").read_text())


def verify_fresh(db):
    assert db.info.server_version == 180007
    assert db.execute("SELECT count(*) AS n FROM pg_tables WHERE schemaname='public'").fetchone()["n"] == 22
    assert db.execute("SELECT count(*) AS n FROM reading_evaluation.job").fetchone()["n"] == 0
    assert db.execute("""
        SELECT tgenabled='O' AS enabled FROM pg_trigger WHERE tgname='trg_enqueue_patient_reading_evaluation'
    """).fetchone()["enabled"]


def run_tests(database):
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.services import patient_reading_evaluation as evaluator

    with admin(database) as db:
        existing = db.execute("SELECT to_regclass('reading_evaluation.job') AS existing").fetchone()["existing"]
        assert bool(existing) == (database == FRESH)
        if existing:
            verify_fresh(db)
            print("PASS complete fresh PostgreSQL 18.7 setup with evaluator trigger")
        provision(db)
        configure(database)
        with TestClient(app) as client:
            suite = Suite(db, client)
            seed(suite)
            if not existing:
                benchmark(suite, "before")
                old_readings = suite.count("SELECT count(*) AS n FROM vital_reading")
                install_upgrade(db)
                assert suite.count("SELECT count(*) AS n FROM vital_reading") == old_readings > 0
                assert suite.count("SELECT count(*) AS n FROM reading_evaluation.job") == 0
                print("PASS upgrade preserved historical readings and started with an empty queue")
            os.environ["READING_EVALUATION_ENABLED"] = "true"
            benchmark(suite, "after")
            suite.step("thresholds, manual and DEVICE, open episode refresh, status and notification deduplication",
                       lambda: check_thresholds(suite))
            suite.pending_id = check_retry(suite, evaluator)
            print("PASS ingestion failure recovery, simultaneous retry, and rollback after a partial evaluation")
            suite.step("patient and clinician isolation, least privilege and deferred claim rollback",
                       lambda: check_security(suite, evaluator))
        with patch.object(evaluator, "RETRY_INTERVAL_SECONDS", 0.05), TestClient(app):
            deadline = monotonic() + 5
            while job(suite, suite.pending_id)["completed_at"] is None and monotonic() < deadline:
                sleep(0.05)
            assert job(suite, suite.pending_id)["completed_at"]
            assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s", (suite.pending_id,)) == 2
            assert suite.count("""
                SELECT count(*) AS n FROM notification WHERE patient_id=%s AND notification_type='CLINICAL_ALERT'
            """, (suite.p1,)) == 4
            print("PASS automatic background recovery completed both rules exactly once")



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fresh", action="store_true", help="Use the initialized empty fresh-install fixture.")
    args = parser.parse_args()
    run_tests(FRESH if args.fresh else UPGRADE)
