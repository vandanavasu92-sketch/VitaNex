"""Exercise both isolated loopback PostgreSQL fixtures and the real FastAPI routes."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import secrets
import subprocess
from statistics import median
from threading import Barrier
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch

import psycopg
from psycopg import errors, sql
from psycopg.rows import dict_row

os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from integration_support import ROOT, Suite

CONTAINER = "vitanex_notification_test_pg18"
PORT = 55443
FRESH = "vitanex_shared_api_eval_fresh"
UPGRADE = "vitanex_shared_api_eval_upgrade"
API = "vitanex_shared_api_eval_fixture"
API_PASSWORD = secrets.token_urlsafe(32)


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
    identifier = sql.Identifier(API)
    if not db.execute("SELECT EXISTS(SELECT FROM pg_roles WHERE rolname=%s) AS found", (API,)).fetchone()["found"]:
        db.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT NOBYPASSRLS").format(identifier))
    db.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(identifier, sql.Literal(API_PASSWORD)))
    for group in ("vitanex_auth", "vitanex_patient", "vitanex_clinician"):
        db.execute(sql.SQL("GRANT {} TO {} WITH INHERIT FALSE, SET TRUE, ADMIN FALSE")
                   .format(sql.Identifier(group), identifier))


def grant_fixture_evaluator(db):
    db.execute(sql.SQL("GRANT vitanex_reading_evaluator TO {} WITH INHERIT FALSE, SET TRUE, ADMIN FALSE")
               .format(sql.Identifier(API)))


def configure(database):
    assert database in {FRESH, UPGRADE}
    os.environ.update({
        "DB_HOST": "127.0.0.1", "DB_PORT": str(PORT), "DB_NAME": database, "DB_API_USER": API,
        "DB_API_PASSWORD": API_PASSWORD,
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


def bp(suite, systolic, diastolic, *, age=0, device=None, token=None, posture="SEATED"):
    return suite.call("POST", "/patients/me/vitals", token or suite.pt1, 201, json={
        "vital_type_id": 1, "source": "MANUAL" if device is None else "DEVICE",
        "recorded_at": (datetime.now(timezone.utc) - timedelta(minutes=age)).isoformat(),
        "device_id": device, "blood_pressure": {"systolic": systolic, "diastolic": diastolic},
        "contexts": [
            {"context_type": "POSTURE", "context_value": posture},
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
    print(f"LATENCY BP POST {label}: n={len(samples)}, median={median(samples):.2f} ms, max={samples[-1]:.2f} ms")
    for actor, path, token in (
        ("patient", "/patients/me/dashboard", suite.pt1),
        ("clinician", "/clinicians/me/dashboard", suite.ct),
    ):
        timings = []
        for _ in range(12):
            start = monotonic()
            suite.call("GET", path, token)
            timings.append((monotonic() - start) * 1000)
        print(f"LATENCY {actor} dashboard {label}: median={median(timings[2:]):.2f} ms")


def check_invalid_ingestion(suite):
    tables = ("vital_reading", "blood_pressure_detail", "step_aggregate", "sleep_session",
              "reading_context", "reading_evaluation.job", "device_status_history",
              "scheduled_reading_occurrence", "alert", "alert_evidence", "notification")

    def counts():
        return [suite.count(f"SELECT count(*) AS n FROM {table}") for table in tables]

    before = counts()
    base = {"recorded_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()}
    for fields in (
        {"vital_type_id": 2, "numeric_value": 500},
        {"vital_type_id": 3, "numeric_value": 100.01},
        {"vital_type_id": 1, "blood_pressure": {"systolic": 301, "diastolic": 90}},
        {"vital_type_id": 1, "source": "DEVICE", "device_id": suite.device,
         "blood_pressure": {"systolic": 80, "diastolic": 85},
         "contexts": [{"context_type": "POSTURE", "context_value": "SEATED"}]},
        {"vital_type_id": 4, "numeric_value": None, "raw_value": None},
    ):
        suite.call("POST", "/patients/me/vitals", suite.pt1, 422, json={**base, **fields})
    for start, end in (
        ("0001-01-01T00:00:00+14:00", "0001-01-01T01:00:00+14:00"),
        ("9999-12-31T22:00:00+00:00", "9999-12-31T23:00:00-14:00"),
    ):
        response = suite.call("POST", "/patients/me/vitals", suite.pt1, 422, json={
            **base, "vital_type_id": 9, "sleep": {"sleep_start": start, "sleep_end": end},
        })
        assert any(
            issue["loc"] == ["body", "sleep"] and "supported UTC datetime range" in issue["msg"]
            for issue in response["detail"]
        )
    for number in ("NaN", "Infinity", "-Infinity"):
        response = suite.client.post(
            "/patients/me/vitals",
            content=f'{{"vital_type_id":2,"recorded_at":"{base["recorded_at"]}","numeric_value":{number}}}',
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {suite.pt1}"},
        )
        assert response.status_code == 422 and response.json()["detail"]
    assert counts() == before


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
    high_device = bp(suite, 190, 96, age=1, device=suite.device)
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
    def disconnect(conn):
        conn.close()
        raise ConnectionError("Injected connection loss after ingestion commit")

    with patch.object(evaluator, "_transport_verified", side_effect=disconnect):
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


def check_security(suite):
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
    with get_api_connection() as conn, conn.transaction(force_rollback=True):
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
        with get_api_connection() as conn, conn.transaction():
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
    db.execute((ROOT / "database/migrations/patient_reading_evaluation_api_role.sql").read_text())


def check_api_membership(db):
    row = db.execute("""
        SELECT inherit_option, set_option, admin_option FROM pg_auth_members
        WHERE member='vitanex_api'::regrole AND roleid='vitanex_reading_evaluator'::regrole
    """).fetchone()
    assert row == {"inherit_option": False, "set_option": True, "admin_option": False}
    assert db.execute("""
        SELECT NOT pg_has_role('vitanex_patient','vitanex_reading_evaluator','SET')
          AND NOT pg_has_role('vitanex_clinician','vitanex_reading_evaluator','SET')
          AND NOT has_table_privilege('vitanex_api','public.alert','INSERT,UPDATE,DELETE') AS safe
    """).fetchone()["safe"]
    for statement in ("SET ROLE vitanex_reading_evaluator", "SELECT reading_evaluation.claim(NULL)",
                      "INSERT INTO public.alert DEFAULT VALUES"):
        with db.transaction(force_rollback=True):
            db.execute("SET LOCAL SESSION AUTHORIZATION vitanex_patient")
            with db.transaction(force_rollback=True):
                try:
                    db.execute(statement)
                except errors.InsufficientPrivilege:
                    pass
                else:
                    raise AssertionError("Patient principal gained evaluator or alert-write access")


def verify_fresh(db):
    assert db.info.server_version == 180007
    assert db.execute("SELECT count(*) AS n FROM pg_tables WHERE schemaname='public'").fetchone()["n"] == 22
    assert db.execute("SELECT count(*) AS n FROM reading_evaluation.job").fetchone()["n"] == 0
    assert db.execute("""
        SELECT tgenabled='O' AS enabled FROM pg_trigger WHERE tgname='trg_enqueue_patient_reading_evaluation'
    """).fetchone()["enabled"]


def check_remote_transport(suite, evaluator):
    for ssl_in_use in (True, False):
        conn = SimpleNamespace(
            info=SimpleNamespace(host="db.example.test", hostaddr="192.0.2.1"),
            pgconn=SimpleNamespace(ssl_in_use=ssl_in_use),
        )
        assert evaluator._transport_verified(conn) is ssl_in_use
    with patch.object(evaluator, "_failure") as failure:
        assert evaluator.process_one(conn=conn) == "unavailable"
        failure.assert_not_called()  # Rejected before accessing transaction state or creating a cursor.

    # Use the real route and database, substituting only the transport metadata
    # for the evaluation preflight after the loopback ingestion has committed.
    verify_transport = evaluator._transport_verified
    with patch.object(evaluator, "_transport_verified", side_effect=lambda _: verify_transport(conn)):
        outcome = bp(suite, 185, 95)
    reading_id = outcome["reading_id"]
    assert outcome["evaluation_status"] == "pending"
    assert suite.count("SELECT count(*) AS n FROM vital_reading WHERE reading_id=%s", (reading_id,)) == 1
    assert suite.count("SELECT count(*) AS n FROM blood_pressure_detail WHERE reading_id=%s", (reading_id,)) == 1
    assert suite.count("SELECT count(*) AS n FROM reading_context WHERE reading_id=%s", (reading_id,)) == 3
    assert job(suite, reading_id) == {"completed_at": None, "attempts": 0}
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s", (reading_id,)) == 0
    assert evaluator.process_one(reading_id) == "completed"
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s AND rule_id=%s",
                       (reading_id, suite.rule)) == 1


def check_role_reset(suite, evaluator):
    from psycopg.pq import TransactionStatus

    from backend.db.connection import get_api_connection

    original = evaluator.evaluate_submission

    def evaluate(conn, reading_id):
        assert conn.info.transaction_status == TransactionStatus.IDLE
        for expected in ("before", "after"):
            with conn.transaction():
                row = conn.execute("""
                    SELECT current_user = session_user AS login_role,
                           nullif(current_setting('app.patient_id',true),'') IS NULL AS no_patient,
                           nullif(current_setting('app.clinician_id',true),'') IS NULL AS no_clinician
                """).fetchone()
                assert all(row.values()), expected
            if expected == "before":
                result = original(conn, reading_id)
        return result

    with patch.object(evaluator, "evaluate_submission", side_effect=evaluate), \
            patch.object(evaluator, "get_api_connection", side_effect=AssertionError("Extra connection opened")):
        assert bp(suite, 120, 80)["evaluation_status"] == "completed"
    with get_api_connection() as conn, conn.transaction():
        conn.execute("SET LOCAL ROLE vitanex_patient")
        assert evaluator.process_one(conn=conn) == "unavailable"
        assert conn.execute("SELECT current_user").fetchone()["current_user"] == "vitanex_patient"


def check_concurrent_and_reassigned(suite, evaluator):
    other_cid = suite.c2 if suite.cid == suite.c1 else suite.c1
    plan = suite.one("""
        INSERT INTO monitoring_plan(patient_id,clinician_id,plan_name,start_date)
        VALUES (%s,%s,'Concurrent fixture',current_date-1) RETURNING plan_id
    """, (suite.p2, other_cid))["plan_id"]
    rule = suite.one("""
        INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,measured_component,high_limit,severity)
        VALUES (%s,1,'THRESHOLD','SYSTOLIC',180,'HIGH') RETURNING rule_id
    """, (plan,))["rule_id"]
    with patch.dict(os.environ, {"READING_EVALUATION_ENABLED": "false"}):
        ids = [bp(suite, value, 95, age=age, token=suite.pt2)["reading_id"]
               for value, age in ((187, 7), (191, 6))]
    assert suite.count("SELECT count(*) AS n FROM alert WHERE primary_rule_id=%s", (rule,)) == 0
    barrier = Barrier(2)
    original = evaluator._evaluate_rule

    def concurrent_rule(cur, reading, rule):
        barrier.wait(timeout=2)
        return original(cur, reading, rule)

    with patch.object(evaluator, "_evaluate_rule", side_effect=concurrent_rule), ThreadPoolExecutor(2) as executor:
        assert list(executor.map(evaluator.process_one, ids)) == ["completed", "completed"]
    alert = suite.one("SELECT alert_id,triggered_at FROM alert WHERE primary_rule_id=%s", (rule,))
    assert suite.count("SELECT count(*) AS n FROM alert WHERE primary_rule_id=%s", (rule,)) == 1
    alert_id = alert["alert_id"]
    assert {r["reading_id"] for r in suite.rows(
        "SELECT reading_id FROM alert_evidence WHERE alert_id=%s", (alert_id,))} == set(ids)
    assert suite.count("SELECT count(*) AS n FROM notification WHERE alert_id=%s", (alert_id,)) == 2

    suite.db.execute("UPDATE patient SET clinician_id=%s WHERE patient_id=%s", (suite.cid, suite.p2))
    reading_id = bp(suite, 193, 96, age=5, token=suite.pt2)["reading_id"]
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE alert_id=%s AND reading_id=%s",
                       (alert_id, reading_id)) == 1
    suite.call("GET", f"/alerts/{alert_id}", suite.ct)
    suite.call("GET", f"/alerts/{alert_id}", suite.other_ct, 404)
    assert {r["recipient_clinician_id"] for r in suite.rows("""
        SELECT recipient_clinician_id FROM notification
        WHERE alert_id=%s AND recipient_clinician_id IS NOT NULL
    """, (alert_id,))} == {suite.cid, other_cid}
    assert suite.count("SELECT count(*) AS n FROM notification WHERE alert_id=%s", (alert_id,)) == 3
    assert suite.one("SELECT triggered_at FROM alert WHERE alert_id=%s", (alert_id,))["triggered_at"] == alert["triggered_at"]


def check_rule_types(suite):
    from psycopg.types.json import Jsonb

    for kind, params, window in (
        ("TREND_CONSECUTIVE", {"direction": "ABOVE", "threshold": 150, "count": 2}, "1 hour"),
        ("PERSISTENCE", {"direction": "ABOVE", "threshold": 150, "minimum_count": 2}, "1 hour"),
        ("BASELINE_DEVIATION", {"direction": "ABOVE", "deviation_percent": 20}, "1 hour"),
        ("THRESHOLD", None, None),
    ):
        suite.db.execute("""
            INSERT INTO alert_rule(plan_id,vital_type_id,rule_type,measured_component,high_limit,
                                   context_type,context_value,rule_parameters,evaluation_window,severity)
            VALUES (%s,1,%s,'SYSTOLIC',150,'POSTURE','SEATED',%s,%s,'MEDIUM')
        """, (suite.plan, kind, Jsonb(params) if params else None, window))
    for value, age in ((100, 59), (100, 58), (160, 57)):
        assert bp(suite, value, 80, age=age)["evaluation_status"] == "completed"
    wrong_context = bp(suite, 190, 85, age=56, posture="STANDING")["reading_id"]
    assert suite.count("SELECT count(*) AS n FROM alert_evidence WHERE reading_id=%s AND rule_id<>%s",
                       (wrong_context, suite.rule)) == 0
    qualified = bp(suite, 195, 85, age=55)["reading_id"]
    assert {r["evidence_type"] for r in suite.rows("""
        SELECT evidence_type FROM alert_evidence WHERE reading_id=%s AND rule_id<>%s
    """, (qualified, suite.rule))} == {"THRESHOLD", "TREND", "PERSISTENCE", "BASELINE"}


def run_tests(database):
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.services import patient_reading_evaluation as evaluator

    with admin(database) as db:
        assert db.info.server_version == 180007
        for table in ("public.patient", "public.vital_reading", "reading_evaluation.job"):
            assert db.execute(f"SELECT NOT EXISTS (SELECT FROM {table}) AS empty").fetchone()["empty"]
        verify_fresh(db)
        provision(db)
        configure(database)
        with TestClient(app) as client:
            suite = Suite(db, client)
            seed(suite)
            if database == UPGRADE:
                assert not db.execute("""
                    SELECT pg_has_role('vitanex_api','vitanex_reading_evaluator','SET') AS can_set
                """).fetchone()["can_set"]
                baseline = bp(suite, 120, 80)["reading_id"]
                queued = job(suite, baseline)
                install_upgrade(db)
                assert job(suite, baseline) == queued and queued["completed_at"] is None
                print("PASS additive upgrade preserved a pending job")
            check_api_membership(db)
            grant_fixture_evaluator(db)
            benchmark(suite, "before")
            os.environ["READING_EVALUATION_ENABLED"] = "true"
            benchmark(suite, "after")
            suite.step("invalid MANUAL and DEVICE API requests have no side effects",
                       lambda: check_invalid_ingestion(suite))
            suite.step("thresholds, manual and DEVICE, open episode refresh, status and notification deduplication",
                       lambda: check_thresholds(suite))
            suite.pending_id = check_retry(suite, evaluator)
            print("PASS ingestion failure recovery, simultaneous retry, and rollback after a partial evaluation")
            suite.step("least privilege, scoped history and deferred claim rollback", lambda: check_security(suite))
            suite.step("same API connection, committed ingestion and transaction-local role reset",
                       lambda: check_role_reset(suite, evaluator))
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
        with patch.object(evaluator, "process_pending"), TestClient(app) as client:
            suite.client = client
            suite.step("remote plaintext rejected; submitted reading and pending job survive and retry",
                       lambda: check_remote_transport(suite, evaluator))
            suite.step("concurrent distinct readings and existing clinician reassignment behavior",
                       lambda: check_concurrent_and_reassigned(suite, evaluator))
            suite.step("all rule types and context matching", lambda: check_rule_types(suite))
            suite.dashboard()
            suite.call("GET", "/clinicians/me/dashboard", suite.ct)
        with db.transaction(force_rollback=True):
            db.execute("REVOKE vitanex_reading_evaluator FROM vitanex_api")
            assert not db.execute("""
                SELECT pg_has_role('vitanex_api','vitanex_reading_evaluator','SET') AS can_set
            """).fetchone()["can_set"]
            assert db.execute("SELECT count(*)>0 AS preserved FROM reading_evaluation.job").fetchone()["preserved"]
        print("PASS grant rollback removes API role access without removing job data")



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fresh", action="store_true", help="Use the initialized empty fresh-install fixture.")
    args = parser.parse_args()
    run_tests(FRESH if args.fresh else UPGRADE)
