"""Test the dashboard on the retained local PostgreSQL 18.7 fixture, rolling back all rows."""

import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import jwt
import psycopg
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["JWT_SECRET_KEY"] = "local-dashboard-integration-fixture-only"

from backend.api import dashboard

DATABASE = "vitanex_simulation_test_pg18"
PORT = 55441
URL = "/clinicians/me/dashboard"


def fixture_connection():
    docker_socket = Path.home() / ".docker" / "run" / "docker.sock"
    if not docker_socket.is_socket():
        docker_socket = Path("/var/run/docker.sock")
    assert docker_socket.is_socket()
    docker = ["docker", "--host", f"unix://{docker_socket}"]
    port = subprocess.check_output([*docker, "port", DATABASE, "5432/tcp"], text=True).strip()
    assert port == f"127.0.0.1:{PORT}", "Unexpected fixture port"
    password = subprocess.check_output([*docker, "exec", DATABASE, "printenv", "POSTGRES_PASSWORD"], text=True).strip()
    return psycopg.connect(
        host="127.0.0.1", hostaddr="127.0.0.1", port=PORT, dbname=DATABASE,
        user="postgres", password=password, row_factory=dict_row, autocommit=True, connect_timeout=5,
    )


def scalar(db, query, params=()):
    return next(iter(db.execute(query, params).fetchone().values()))


@contextmanager
def dashboard_connection(db):
    with db.transaction():
        yield db
    db.execute("RESET ROLE")


def add_clinician(db, label):
    return scalar(db, """INSERT INTO public.clinician(first_name,last_name,email)
        VALUES ('Fixture',%s,%s) RETURNING clinician_id""", (label, f"{uuid4()}@example.test"))


def add_patient(db, clinician, name):
    return scalar(db, """INSERT INTO public.patient(clinician_id,first_name,last_name,date_of_birth,email)
        VALUES (%s,%s,'Fixture',DATE '1990-01-01',%s) RETURNING patient_id""", (clinician, name, f"{uuid4()}@example.test"))


def add_reading(db, patient, vital, timestamp, quality="VALID"):
    reading = scalar(db, """INSERT INTO public.vital_reading
        (patient_id,vital_type_id,numeric_value,recorded_at,received_at,source,quality_status)
        VALUES (%s,%s,%s,%s,greatest(clock_timestamp(),%s),'MANUAL',%s) RETURNING reading_id""",
        (patient, vital, None if vital == 1 else 96, timestamp, timestamp, quality))
    if vital == 1:
        db.execute("INSERT INTO public.blood_pressure_detail(reading_id,systolic,diastolic) VALUES (%s,121,79)", (reading,))
    return reading


def check_dashboard(db):
    app = FastAPI()
    app.include_router(dashboard.router)
    now = scalar(db, "SELECT now()")
    day = timedelta(days=1)
    clinician = add_clinician(db, "Scope")
    other = add_clinician(db, "Other")
    first = add_patient(db, clinician, "First")
    second = add_patient(db, clinician, "Second")
    one_vital = add_patient(db, clinician, "One vital")
    expired = add_patient(db, clinician, "Expired")
    foreign = add_patient(db, other, "Other")
    for patient in (first, second):
        bp = add_reading(db, patient, 1, now - day / 2)
        spo2 = add_reading(db, patient, 3, now - day / 2)
        if patient == first:
            expected_bp, expected_spo2 = bp, spo2
    add_reading(db, one_vital, 3, now - timedelta(hours=1))
    add_reading(db, foreign, 3, now - timedelta(minutes=1))
    historical = add_reading(db, first, 3, now - 80 * day)
    old = add_reading(db, expired, 3, now - 20 * day)
    add_reading(db, first, 3, now - timedelta(minutes=5), "INVALID")
    add_reading(db, first, 3, now + day)

    plans = {}
    for patient in (first, expired):
        plans[patient] = scalar(db, """INSERT INTO public.monitoring_plan
            (patient_id, clinician_id, plan_name, start_date, end_date)
            VALUES (%s,%s,'Fixture plan',CURRENT_DATE-90,CURRENT_DATE+%s) RETURNING plan_id""",
            (patient, clinician, -10 if patient == expired else 1))
    def rule(patient, vital, component, low):
        return scalar(db, """INSERT INTO public.alert_rule
            (plan_id,vital_type_id,rule_type,measured_component,low_limit,severity)
            VALUES (%s,%s,'THRESHOLD',%s,%s,'HIGH') RETURNING rule_id""",
            (plans[patient], vital, component, low))
    oxygen_rule = rule(first, 3, None, 92)
    rule(expired, 3, None, 93)
    rule(first, 1, "SYSTOLIC", 100)
    rule(first, 1, "DIASTOLIC", 70)
    rule(first, 1, "DIASTOLIC", 72)
    alert = scalar(db, """INSERT INTO public.alert
        (patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at)
        VALUES (%s,3,%s,%s,'HIGH',%s,%s) RETURNING alert_id""", (first, oxygen_rule, clinician, now - 80 * day, now - 80 * day))
    db.execute("""INSERT INTO public.alert_evidence
        (alert_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at)
        VALUES (%s,%s,%s,'THRESHOLD',96,%s)""", (alert, historical, oxygen_rule, now - 80 * day))
    evidence_before = db.execute("SELECT * FROM public.alert_evidence WHERE alert_id=%s", (alert,)).fetchall()

    # The JWT role denial uses the actual dependency. Only the synthetic
    # clinician identity is overridden for the assigned-patient SQL checks.
    with TestClient(app) as client, patch.object(dashboard, "get_api_connection", lambda: dashboard_connection(db)):
        token = jwt.encode({"sub": "1", "role": "PATIENT", "exp": datetime.now(timezone.utc) + day},
                           os.environ["JWT_SECRET_KEY"], algorithm="HS256")
        assert client.get(URL, headers={"Authorization": f"Bearer {token}"}).status_code == 401
        app.dependency_overrides[dashboard.get_current_clinician] = lambda: clinician

        def get(status=200, **params):
            response = client.get(URL, params=params)
            assert response.status_code == status, (response.status_code, response.text)
            return response.json()

        default = get()
        assert default["trend_patient_id"] == first and get()["trend_patient_id"] == first
        assert {p["patient_id"] for p in default["trend_patients"]} == {first, second, expired, one_vital}
        assert default["priority_attention"][0]["reading_id"] == historical
        spo = default["monitoring_trends"]["spo2"]
        bp = default["monitoring_trends"]["blood_pressure"]
        assert [r["reading_id"] for r in spo["readings"]] == [expected_spo2]
        assert [r["reading_id"] for r in bp["readings"]] == [expected_bp]
        assert (bp["readings"][0]["systolic"], bp["readings"][0]["diastolic"]) == (121, 79)
        assert (spo["canonical_unit"], bp["canonical_unit"]) == ("%", "mmHg")
        assert spo["thresholds"][0]["low_limit"] == 92
        assert [(r["measured_component"], r["low_limit"]) for r in bp["thresholds"]] == [("SYSTOLIC", 100)]
        assert spo["alert_id"] is None
        assert db.execute("SELECT * FROM public.alert_evidence WHERE alert_id=%s", (alert,)).fetchall() == evidence_before

        for window, days in (("24h", 1), ("7d", 7), ("30d", 30)):
            body = get(trend_patient_id=expired, trend_window=window)
            for trend in body["monitoring_trends"].values():
                assert trend["patient_id"] == expired
                assert datetime.fromisoformat(trend["to_at"]) - datetime.fromisoformat(trend["from_at"]) == days * day
                assert trend["thresholds"] == []
            oxygen = body["monitoring_trends"]["spo2"]
            assert oxygen["anchor_reading_id"] == old and oxygen["last_reading_at"] is not None
            assert [r["reading_id"] for r in oxygen["readings"]] == ([old] if days == 30 else [])

        get(422, trend_window="12h")
        get(422, trend_patient_id="0")
        assert get(404, trend_patient_id=foreign) == get(404, trend_patient_id=9223372036854775807)
        empty_clinician = add_clinician(db, "Empty")
        app.dependency_overrides[dashboard.get_current_clinician] = lambda: empty_clinician
        assert get()["monitoring_trends"] == {"blood_pressure": None, "spo2": None}
        app.dependency_overrides[dashboard.get_current_clinician] = lambda: clinician
        db.execute("""INSERT INTO public.vital_reading
            (patient_id,vital_type_id,numeric_value,recorded_at,received_at,source)
            SELECT %s,3,96,now() - make_interval(mins=>n),now(),'MANUAL' FROM generate_series(1,201) AS n""",
            (second,))
        many = get(trend_patient_id=second)["monitoring_trends"]["spo2"]
        assert len(many["readings"]) == 200 and many["truncated"]
        assert [r["recorded_at"] for r in many["readings"]] == sorted(r["recorded_at"] for r in many["readings"])
    print("PASS dashboard assignment, JWT role, rolling windows, expired plans, threshold ambiguity, history and capped series")


def benchmark(db):
    original = {"__name__": "original_dashboard"}
    source = subprocess.check_output(["git", "show", "HEAD:backend/api/dashboard.py"], cwd=ROOT, text=True)
    exec(compile(source, "<baseline dashboard>", "exec"), original)
    original["get_api_connection"] = lambda: dashboard_connection(db)
    end = date.fromisoformat(str(scalar(db, "SELECT CURRENT_DATE")))
    common = dict(adherence_from=end - timedelta(days=29), adherence_to=end, limit=5, clinician_id=34)
    before = lambda: original["get_clinician_dashboard"](**common)
    after = lambda: dashboard.get_clinician_dashboard(**common, trend_patient_id=None, trend_window="7d")
    measurements = ([], [])
    with patch.object(dashboard, "get_api_connection", lambda: dashboard_connection(db)):
        for iteration in range(35):
            order = (0, 1) if iteration % 2 == 0 else (1, 0)
            for index in order:
                start = perf_counter()
                (before, after)[index]()
                if iteration >= 5:
                    measurements[index].append((perf_counter() - start) * 1000)
    print(f"Dashboard median (30 paired calls, clinician 34, same fixture and adherence dates): "
          f"before {median(measurements[0]):.2f} ms, after {median(measurements[1]):.2f} ms")


if __name__ == "__main__":
    with fixture_connection() as db:
        assert scalar(db, "SELECT current_database()") == DATABASE and db.info.server_version == 180007
        assert scalar(db, "SELECT to_regclass('simulation.checkpoint') IS NOT NULL")
        with db.transaction(force_rollback=True):
            check_dashboard(db)
        with db.transaction():
            db.execute("SET TRANSACTION READ ONLY")
            benchmark(db)
