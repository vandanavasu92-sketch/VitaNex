"""Rollback-only patient portal tests in the verified local PostgreSQL 18.7 fixture."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from run_dashboard_trends_integration import (
    DATABASE, ROOT, add_clinician, add_patient, dashboard_connection, fixture_connection, scalar,
)
from backend.api import clinical_workflows, clinicians, monitoring, vitals

UTC = timezone.utc
DUE = "date_trunc('hour', now()) - interval '1 hour'"


def run(db):
    assert scalar(db, "SELECT current_database()") == DATABASE and db.info.server_version == 180007
    assert scalar(db, "SELECT to_regclass('simulation.checkpoint') IS NOT NULL")
    migration = (ROOT / "database/migrations/simulated_device_sync.sql").read_text()
    body = migration.split("BEGIN;", 1)[1].rsplit("COMMIT;", 1)[0]

    with db.transaction(force_rollback=True):
        db.execute(body)
        db.execute("SET LOCAL TIME ZONE 'UTC'")
        patient = add_patient(db, 34, "Portal fixture")
        other = add_patient(db, 34, "Other portal fixture")
        outsider = add_clinician(db, "Unassigned")
        add_patient(db, outsider, "Outside scope")
        z_patient = add_patient(db, 34, "ZZZ sorting fixture")
        a_patient = add_patient(db, 34, "AAA sorting fixture")
        app = FastAPI()
        app.include_router(clinicians.router)
        app.include_router(monitoring.router)
        app.dependency_overrides[clinicians.get_current_clinician] = lambda: 34
        app.include_router(vitals.router)
        app.include_router(clinical_workflows.router)
        app.dependency_overrides[vitals.get_current_patient] = lambda: patient
        app.dependency_overrides[clinical_workflows.get_current_actor] = lambda: {"role": "PATIENT", "patient_id": patient}

        def add_device(owner, status, kind="SMARTWATCH"):
            return scalar(db, """INSERT INTO public.device
                (patient_id,device_type,device_name,device_identifier,current_status,last_sync_at)
                VALUES (%s,%s,'Fixture device',%s,%s,now()-interval '5 days') RETURNING device_id""",
                (owner, kind, uuid4().hex, status))

        def sync_state(device_id):
            return db.execute("""SELECT current_status,last_sync_at,
                (SELECT count(*) FROM public.device_status_history h WHERE h.device_id=d.device_id
                 AND h.event_type='SYNC_SUCCESS' AND h.event_details->>'source'='simulated_reading') AS syncs
                FROM public.device d WHERE d.device_id=%s""", (device_id,)).fetchone()

        connected = add_device(patient, "CONNECTED")
        low = add_device(patient, "LOW_BATTERY")
        offline = add_device(patient, "DISCONNECTED")
        foreign = add_device(other, "CONNECTED")
        thermometer = add_device(patient, "CONNECTED", "THERMOMETER")
        old_sync = sync_state(connected)["last_sync_at"]
        now = datetime.now(UTC)

        def submit(client, source="MANUAL", device_id=None, minutes=4, vital=2, value=75):
            data = {"vital_type_id": vital, "numeric_value": value,
                    "recorded_at": (now - timedelta(minutes=minutes)).isoformat(), "source": source}
            if device_id is not None:
                data["device_id"] = device_id
            return client.post("/patients/me/vitals", json=data)

        with TestClient(app) as client, \
             patch.object(vitals, "get_api_connection", lambda: dashboard_connection(db)), \
             patch.object(clinical_workflows, "get_api_connection", lambda: dashboard_connection(db)), \
             patch.object(clinicians, "get_api_connection", lambda: dashboard_connection(db)), \
             patch.object(monitoring, "get_api_connection", lambda: dashboard_connection(db)):
            assert submit(client).status_code == 201
            assert sync_state(connected)["syncs"] == 0
            assert submit(client, "DEVICE", foreign).status_code == 404
            assert submit(client, "DEVICE", connected, vital=4).status_code == 422
            assert submit(client, "DEVICE", connected).status_code == 201
            assert submit(client, "DEVICE", connected, minutes=3).status_code == 201
            assert submit(client, "DEVICE", offline).status_code == 201
            assert sync_state(connected)["syncs"] == 1
            assert sync_state(connected)["last_sync_at"] > now - timedelta(seconds=1) > old_sync
            assert sync_state(foreign)["syncs"] == sync_state(offline)["syncs"] == 0
            assert sync_state(offline)["current_status"] == "DISCONNECTED"
            with db.transaction(force_rollback=True):
                assert submit(client, "DEVICE", low).status_code == 201
                assert sync_state(low)["syncs"] == 1 and sync_state(low)["current_status"] == "LOW_BATTERY"
            assert sync_state(low)["syncs"] == 0

            db.execute("""INSERT INTO public.vital_reading
                (patient_id,vital_type_id,numeric_value,source,quality_status,recorded_at,received_at)
                VALUES (%s,2,72,'MANUAL','INVALID',now(),now()),
                       (%s,2,73,'MANUAL','VALID',now()+interval '1 day',now()+interval '1 day')""",
                (patient, patient))
            history = client.get("/patients/me/vitals", params={"valid_only": "true", "vital_type_id": 2, "limit": 5}).json()
            assert len(history["items"]) == 4
            assert all(row["quality_status"] == "VALID" and datetime.fromisoformat(row["recorded_at"]) <= now
                       for row in history["items"])
            device_reading = scalar(db, "SELECT max(reading_id) FROM public.vital_reading WHERE device_id=%s", (connected,))
            assert client.get(f"/patients/me/vitals/{device_reading}").json()["device_name"] == "Fixture device"
            plan_id, alert = check_notifications(db, client, patient, other)
            check_clinician_views(db, client, app, patient, other, outsider, plan_id, alert)
            check_schedule_devices(client, patient, plan_id, connected, foreign, thermometer)
            people = client.get("/clinicians/patients").json()
            labels = [(f"{p['first_name']} {p['last_name']}".lower(), p["patient_id"]) for p in people]
            assert labels == sorted(labels)
            visible_ids = [p["patient_id"] for p in people]
            assert visible_ids.index(a_patient) < visible_ids.index(z_patient)
            assert all(p["clinician_id"] == 34 for p in people)
            print("PASS alphabetical assigned patients, RLS scope and authorized reading device name")
        print("PASS patient device ingestion, stale sync eligibility, ownership, rollback and valid-only history")

        schedule = scalar(db, """INSERT INTO public.monitoring_schedule
            (plan_id,vital_type_id,frequency_type,interval_minutes,expected_source,device_id,effective_from)
            SELECT plan_id,3,'INTERVAL',60,'DEVICE',%s,now()-interval '3 hours'
            FROM public.monitoring_plan WHERE patient_id=%s AND status='ACTIVE' RETURNING schedule_id""", (low, patient))
        db.execute("INSERT INTO simulation.approved_patient VALUES (%s)", (patient,))
        db.execute("UPDATE simulation.execution_control SET enabled=true WHERE singleton")
        with dashboard_connection(db):
            db.execute("SET LOCAL ROLE vitanex_simulation")
            for due, expected in ((DUE, "inserted"), ("date_trunc('hour', now())", "inserted"), (DUE, "duplicate")):
                actual = scalar(db, f"SELECT status FROM simulation.insert_reading(%s, {due}, false, %s)",
                                (schedule, Jsonb({"numeric_value": 95, "contexts": {}})))
                assert actual == expected
        assert sync_state(low)["syncs"] == 1 and sync_state(low)["current_status"] == "LOW_BATTERY"
        assert scalar(db, "SELECT count(*) FROM simulation.reading_origin WHERE schedule_id=%s", (schedule,)) == 2
        event_bytes = scalar(db, "SELECT pg_column_size(h) FROM public.device_status_history h WHERE h.device_id=%s", (low,))
        print(f"PASS simulator batch coalescing, duplicate retry and low-battery status. Fixture sync row: {event_bytes} bytes before indexes.")


def check_notifications(db, client, patient, other):
    follow_up = scalar(db, """INSERT INTO public.follow_up
        (patient_id,clinician_id,followup_type,description,assigned_at,due_at)
        VALUES (%s,34,'REMEASURE','Synthetic follow-up task for demonstration.',
                now()-interval '2 days',now()-interval '1 day') RETURNING followup_id""", (patient,))
    db.execute("""INSERT INTO public.follow_up
        (patient_id,clinician_id,followup_type,description,due_at)
        VALUES (%s,34,'OTHER','Clinician-authored fixture text.',now()+interval '1 day')""", (patient,))
    db.execute("""INSERT INTO public.follow_up
        (patient_id,clinician_id,followup_type,description,due_at,status)
        VALUES (%s,34,'DEVICE_CHECK','Second upcoming fixture.',now()+interval '2 days','OPEN'),
               (%s,34,'OTHER','Cancelled fixture.',now()+interval '3 days','CANCELLED')""", (patient, patient))
    plan_id = scalar(db, """INSERT INTO public.monitoring_plan
        (patient_id,clinician_id,plan_name,start_date) VALUES (%s,34,'Portal plan',CURRENT_DATE-1)
        RETURNING plan_id""", (patient,))
    schedule = scalar(db, """INSERT INTO public.monitoring_schedule
        (plan_id,vital_type_id,frequency_type,scheduled_time,expected_source)
        VALUES (%s,2,'DAILY',TIME '08:00','MANUAL') RETURNING schedule_id""", (plan_id,))
    occurrence = scalar(db, """INSERT INTO public.scheduled_reading_occurrence
        (schedule_id,due_at,grace_deadline_at) VALUES (%s,now()+interval '1 day',now()+interval '25 hours')
        RETURNING occurrence_id""", (schedule,))
    rule = scalar(db, """INSERT INTO public.alert_rule
        (plan_id,vital_type_id,rule_type,low_limit,severity)
        VALUES (%s,2,'THRESHOLD',60,'HIGH') RETURNING rule_id""", (plan_id,))
    alert = scalar(db, """INSERT INTO public.alert
        (patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at)
        VALUES (%s,2,%s,34,'HIGH',now(),now()) RETURNING alert_id""", (patient, rule))
    for kind, followup_id, occurrence_id, alert_id in (
        ("FOLLOWUP_DUE", follow_up, None, None), ("UPCOMING_READING", None, occurrence, None),
        ("CLINICAL_ALERT", None, None, alert), ("UPCOMING_READING", None, None, None),
        ("UPCOMING_READING", None, None, None),
    ):
        db.execute("""INSERT INTO public.notification
            (patient_id,recipient_patient_id,notification_type,title,message,status,sent_at,followup_id,occurrence_id,alert_id)
            VALUES (%s,%s,%s,'Fixture notification','Generic fixture message','SENT',now(),%s,%s,%s)""",
            (patient, patient, kind, followup_id, occurrence_id, alert_id))
    db.execute("""INSERT INTO public.notification
        (patient_id,recipient_patient_id,notification_type,title,message,status,sent_at)
        VALUES (%s,%s,'UPCOMING_READING','Foreign','Private fixture message','SENT',now())""", (other, other))

    response = client.get("/notifications")
    assert response.status_code == 200, response.text
    messages = response.json()
    assert len(messages) == 5
    follow_context = next(row["context"] for row in messages if row["notification_type"] == "FOLLOWUP_DUE")
    assert follow_context["kind"] == "followup" and datetime.fromisoformat(follow_context["at"]).utcoffset() == timedelta(0)
    assert sum(row.get("context", {}).get("kind") == "reading" for row in messages) == 1
    assert len({row["notification_id"] for row in messages}) == 5
    assert "Repeat measurement. Due " in next(row["message"] for row in messages if row["notification_type"] == "FOLLOWUP_DUE")
    upcoming = [row["message"] for row in messages if row["notification_type"] == "UPCOMING_READING"]
    assert sum("Heart Rate" in message and "UTC" in message for message in upcoming) == 1
    assert upcoming.count("Generic fixture message") == 2
    assert "Heart Rate" in next(row["message"] for row in messages if row["notification_type"] == "CLINICAL_ALERT")
    notification_id = messages[0]["notification_id"]
    marked = client.patch(f"/my/notifications/{notification_id}/read")
    assert marked.is_success, marked.text
    assert len(client.get("/my/notifications", params={"unread_only": "true"}).json()) == 4
    assert any(row["status"] == "READ" and row["read_at"] for row in client.get("/notifications").json())
    overdue = client.get("/my/follow-ups", params={"overdue_only": "true"}).json()
    assert len(overdue) == 1 and overdue[0]["description"] == "A repeat measurement is listed for clinician review."
    rows = client.get("/my/follow-ups").json()
    assert [row["followup_type"] for row in rows] == ["REMEASURE", "OTHER", "DEVICE_CHECK", "OTHER"]
    assert rows[1]["description"] == "Clinician-authored fixture text." and rows[-1]["status"] == "CANCELLED"
    assert scalar(db, "SELECT description FROM public.follow_up WHERE followup_id=%s", (follow_up,)) == (
        "Synthetic follow-up task for demonstration."
    )

    # Run the generator's alert and evidence stages for one synthetic rule in this fixture.
    seed_rule = scalar(db, """INSERT INTO public.alert_rule
        (plan_id,vital_type_id,rule_type,low_limit,severity)
        VALUES (%s,2,'THRESHOLD',60,'CRITICAL') RETURNING rule_id""", (plan_id,))
    db.execute("""INSERT INTO public.vital_reading
        (patient_id,vital_type_id,numeric_value,source,recorded_at,received_at)
        VALUES (%s,2,60,'MANUAL',now()-interval '1 hour',now()),
               (%s,2,59,'MANUAL',now()-interval '30 minutes',now()),
               (%s,2,58,'MANUAL',now()-interval '15 minutes',now())""", (patient, patient, patient))
    generator = (ROOT / "data/generators/clinical_demo_data.sql").read_text()
    seed_query = generator.split("CREATE TEMP TABLE demo_alert_seed", 1)[1].split(";", 1)[0]
    db.execute("CREATE TEMP TABLE demo_alert_seed" + seed_query.replace(
        "WHERE r.enabled", "WHERE r.rule_id = %s AND r.enabled",
    ), (seed_rule,))
    for stage in ("INSERT INTO alert(", "WITH evidence AS ("):
        db.execute(stage + generator.split(stage, 1)[1].split(";", 1)[0])
    assert db.execute("""SELECT a.severity, e.observed_value, e.evidence_type
        FROM public.alert a JOIN public.alert_evidence e USING (alert_id)
        WHERE a.primary_rule_id=%s ORDER BY e.evidence_id""", (seed_rule,)).fetchall() == [
        {"severity": "CRITICAL", "observed_value": 59, "evidence_type": "THRESHOLD"},
        {"severity": "CRITICAL", "observed_value": 58, "evidence_type": "THRESHOLD"},
    ]
    reading = scalar(db, """SELECT reading_id FROM public.vital_reading
        WHERE patient_id=%s AND vital_type_id=2 AND numeric_value=60""", (patient,))
    db.execute("""INSERT INTO public.alert_evidence
        (alert_id,reading_id,rule_id,evidence_type,observed_value,evaluated_at)
        VALUES (%s,%s,%s,'THRESHOLD',60,now())""", (alert, reading, rule))
    print("PASS patient notification ownership, structured timestamps, legacy fallbacks, read transitions and follow-up ordering")
    return plan_id, alert


def check_clinician_views(db, client, app, patient, other, outsider, plan_id, alert):
    app.dependency_overrides[clinical_workflows.get_current_actor] = lambda: {"role": "CLINICIAN", "clinician_id": 34}
    follow_up = scalar(db, "SELECT min(followup_id) FROM public.follow_up WHERE patient_id=%s", (patient,))
    occurrence = scalar(db, """SELECT min(o.occurrence_id) FROM public.scheduled_reading_occurrence o
        JOIN public.monitoring_schedule s USING (schedule_id) WHERE s.plan_id=%s""", (plan_id,))
    for owner, recipient, kind, alert_id, followup_id, occurrence_id in (
        (patient, 34, "CLINICAL_ALERT", alert, None, None),
        (patient, 34, "FOLLOWUP_DUE", None, follow_up, None),
        (patient, 34, "UPCOMING_READING", None, None, occurrence),
        (patient, 34, "UPCOMING_READING", None, None, None),
        (other, outsider, "UPCOMING_READING", None, None, None),
    ):
        db.execute("""INSERT INTO public.notification
            (patient_id,recipient_clinician_id,notification_type,title,message,status,sent_at,alert_id,followup_id,occurrence_id)
            VALUES (%s,%s,%s,'Clinician fixture','Generic clinician fixture','SENT',now(),%s,%s,%s)""",
            (owner, recipient, kind, alert_id, followup_id, occurrence_id))
    notifications = [item for item in client.get("/notifications").json() if item["title"] == "Clinician fixture"]
    assert len(notifications) == 4 and all(item["patient_id"] == patient for item in notifications)
    assert {item.get("context", {}).get("kind") for item in notifications} == {None, "followup", "reading"}
    assert {"High clinical alert for Heart Rate.", "Generic clinician fixture"} <= {item["message"] for item in notifications}
    rows = client.get("/follow-ups", params={"patient_id": patient}).json()
    assert rows[0]["display_description"] == "A repeat measurement is listed for clinician review."
    assert rows[0]["description"] == "Synthetic follow-up task for demonstration."
    assert rows[1]["display_description"] == rows[1]["description"] == "Clinician-authored fixture text."

    response = client.get(f"/alerts/{alert}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["alert"]["canonical_unit"] == "bpm" and body["alert"]["clinician_name"]
    assert body["evidence"][0]["within_current_limits"]
    rule_id = body["alert"]["primary_rule_id"]
    db.execute("UPDATE public.alert_rule SET low_limit=61 WHERE rule_id=%s", (rule_id,))
    assert not client.get(f"/alerts/{alert}").json()["evidence"][0]["within_current_limits"]
    app.dependency_overrides[clinical_workflows.get_current_clinician] = lambda: outsider
    assert client.get(f"/alerts/{alert}").status_code == 404
    app.dependency_overrides[clinical_workflows.get_current_clinician] = lambda: 34
    plan = client.get("/patients/me/monitoring-plan").json()
    assert plan["plan_id"] == plan_id and plan["plan_name"] == "Portal plan"
    assert plan["assigned_clinician_id"] == 34 and plan["assigned_clinician_name"] and plan["effective_status"] == "ACTIVE"
    history = client.get(f"/clinicians/patients/{patient}/monitoring-plans").json()
    assert history[0]["plan_id"] == plan_id and history[0]["clinician_name"]
    print("PASS clinician enrichment, unlinked fallback, alert threshold equality, unassigned alert denial and plan overview data")


def check_schedule_devices(client, patient, plan_id, connected, foreign, thermometer):
    url = f"/clinicians/patients/{patient}/monitoring-plans/{plan_id}/schedules"
    body = {
        "vital_type_id": 2, "frequency_type": "DAILY", "scheduled_time": "10:00:00",
        "grace_period_minutes": 30, "expected_source": "DEVICE",
    }
    for device, status in ((thermometer, 422), (foreign, 404)):
        result = client.post(url, json={**body, "device_id": device})
        assert result.status_code == status, result.text
    created = client.post(url, json={**body, "device_id": connected})
    assert created.status_code == 201, created.text
    schedule_id = created.json()["schedule_id"]
    for device, status in ((thermometer, 422), (foreign, 404)):
        result = client.patch(f"{url}/{schedule_id}", json={"device_id": device})
        assert result.status_code == status, result.text
    schedules = client.get(url).json()
    selected = next(row for row in schedules if row["schedule_id"] == schedule_id)
    assert selected["device_id"] == connected and selected["device_name"] == "Fixture device"
    print("PASS create and edit reject incompatible and foreign devices and retain the authorized device")


def check_audit(db):
    from run_synthetic_alert_audit_integration import read_audit

    existing = scalar(db, "SELECT min(alert_id) FROM public.alert")
    missing = 9223372036854775807
    findings = [row for row in read_audit(db, [existing, missing]) if row["section"] == "ALERT"]
    assert {row["alert_id"] for row in findings} == {existing, missing}
    assert any(row["alert_id"] == missing and row["proposed_action"] == "NOT_FOUND" for row in findings)
    print("PASS read-only alert audit scope and missing-ID reporting")


if __name__ == "__main__":
    with fixture_connection() as connection:
        run(connection)
        check_audit(connection)
