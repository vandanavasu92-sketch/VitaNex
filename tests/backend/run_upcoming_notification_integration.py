"""Validate reminder integrity and legacy behavior on the retained PostgreSQL fixture."""

from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import errors

from run_dashboard_trends_integration import (
    DATABASE, ROOT, add_clinician, add_patient, dashboard_connection, fixture_connection, scalar,
)
from backend.api import clinical_workflows, dashboard


MIGRATION = ROOT / "database/migrations/upcoming_reading_notification_integrity.sql"
AUDIT = ROOT / "database/audits/upcoming_reading_notifications.sql"
GENERATOR = ROOT / "data/generators/clinical_demo_data.sql"
LEGACY_MESSAGE = "Please complete your next scheduled reading."


def audit_results(db, query):
    with db.cursor() as cur:
        cur.execute(query, prepare=False)
        rows = []
        while True:
            if cur.description is not None:
                rows.extend(cur.fetchall())
            if not cur.nextset():
                return rows


def insert_reminder(db, patient, *, clinician=None, occurrence=None, message=LEGACY_MESSAGE):
    return scalar(db, """INSERT INTO public.notification
        (patient_id, recipient_patient_id, recipient_clinician_id, notification_type,
         occurrence_id, title, priority, message, status, sent_at)
        VALUES (%s,%s,%s,'UPCOMING_READING',%s,'Upcoming reading reminder','LOW',%s,'SENT',now())
        RETURNING notification_id""", (patient, patient if clinician is None else None, clinician, occurrence, message))


def add_occurrence(db, plan, vital):
    schedule = scalar(db, """INSERT INTO public.monitoring_schedule
        (plan_id, vital_type_id, frequency_type, scheduled_time, expected_source)
        VALUES (%s,%s,'DAILY',TIME '08:00','MANUAL') RETURNING schedule_id""", (plan, vital))
    return scalar(db, """INSERT INTO public.scheduled_reading_occurrence
        (schedule_id, due_at, grace_deadline_at)
        VALUES (%s, now()+interval '1 hour', now()+interval '90 minutes') RETURNING occurrence_id""", (schedule,))


def expect_error(db, error, operation):
    try:
        with db.transaction(force_rollback=True):
            operation()
    except error:
        return
    raise AssertionError(f"Expected {error.__name__}")


def run(db):
    assert scalar(db, "SELECT current_database()") == DATABASE and db.info.server_version == 180007
    audit = AUDIT.read_text()
    audit_body = audit.split("BEGIN TRANSACTION READ ONLY;", 1)[1].rsplit("ROLLBACK;", 1)[0]
    migration = MIGRATION.read_text().split("BEGIN;", 1)[1].rsplit("COMMIT;", 1)[0]

    with db.transaction(force_rollback=True):
        db.execute("SET LOCAL TIME ZONE 'UTC'")
        clinician = add_clinician(db, "Reminder")
        other_clinician = add_clinician(db, "Other")
        patient = add_patient(db, clinician, "Reminder")
        other_patient = add_patient(db, other_clinician, "Other")
        # Simulate rows that predate the migration even on a patched isolated fixture.
        had_guard = scalar(db, """SELECT EXISTS (SELECT 1 FROM pg_trigger
            WHERE tgrelid='public.notification'::regclass AND tgname='trg_notification_upcoming_occurrence')""")
        if had_guard:
            db.execute("ALTER TABLE public.notification DISABLE TRIGGER trg_notification_upcoming_occurrence")
        legacy = [insert_reminder(db, patient) for _ in range(2)]
        foreign = insert_reminder(db, other_patient)
        other_notice = insert_reminder(db, other_patient, clinician=other_clinician)
        legacy_pending = insert_reminder(db, patient)
        db.execute("UPDATE public.notification SET status='PENDING',sent_at=NULL WHERE notification_id=%s", (legacy_pending,))
        db.execute(migration)
        db.execute(migration)
        assert not scalar(db, """SELECT has_function_privilege(
            'vitanex_patient','public.vitanex_require_upcoming_reading_occurrence()', 'EXECUTE')""")

        plan = scalar(db, """INSERT INTO public.monitoring_plan (patient_id,clinician_id,plan_name,start_date)
            VALUES (%s,%s,'Reminder fixture',CURRENT_DATE) RETURNING plan_id""", (patient, clinician))
        first = add_occurrence(db, plan, 2)
        add_occurrence(db, plan, 3)
        authored = "Follow your clinician's measurement instructions."
        clinician_notice = insert_reminder(db, patient, clinician=clinician, occurrence=first, message=authored)

        # Exercise the real seed statement for this isolated cohort, including retry.
        anchor = "title, message, occurrence_id)"
        seed = "INSERT INTO notification(patient_id, recipient_patient_id, notification_type, priority,\n" + (
            "                         " + anchor + GENERATOR.read_text().split(anchor, 1)[1].split(";", 1)[0]
        )
        seed = seed.replace("WHERE o.status", "WHERE p.patient_id = %s AND o.status", 1)
        assert db.execute(seed, (patient,)).rowcount == 2
        assert db.execute(seed, (patient,)).rowcount == 0
        expect_error(db, errors.UniqueViolation, lambda: insert_reminder(db, patient, occurrence=first))
        expect_error(db, errors.CheckViolation, lambda: insert_reminder(db, patient))
        expect_error(db, errors.RaiseException,
                     lambda: db.execute("INSERT INTO public.notification(patient_id,recipient_patient_id,notification_type,title,message,occurrence_id) VALUES (%s,%s,'UPCOMING_READING','Fixture','Fixture',-1)", (patient,patient)))
        expect_error(db, errors.RaiseException, lambda: insert_reminder(db, other_patient, occurrence=first))
        expect_error(db, errors.CheckViolation, lambda: db.execute(
            "UPDATE public.notification SET occurrence_id=NULL WHERE notification_id=%s", (clinician_notice,)))
        print("PASS seed insert and retry, distinct occurrences and recipients, missing and foreign link rejection")

        # Existing in-app delivery updates status and sent_at without rewriting the historical association.
        with db.transaction():
            db.execute("SET LOCAL ROLE vitanex_service")
            expect_error(db, errors.CheckViolation, lambda: insert_reminder(db, patient))
            assert db.execute("""UPDATE public.notification SET status='SENT',sent_at=now()
                WHERE patient_id=%s AND status='PENDING'""", (patient,)).rowcount == 3
        db.execute("RESET ROLE")

        records = audit_results(db, audit_body)
        matched = {row["notification_id"]: row for row in records if row.get("notification_id") in legacy}
        assert set(matched) == set(legacy)
        assert all(row["identical_visible_rows"] == 3 and row["proposed_action"] == "KEEP_EXISTING_RECORD"
                   for row in matched.values())
        assert all(row["association_assessment"] == "MATCHES_LEGACY_SEED_TEMPLATE" for row in matched.values())
        assert scalar(db, """SELECT count(*) FROM public.notification WHERE notification_id=ANY(%s)
            AND occurrence_id IS NULL""", (legacy,)) == 2
        print("PASS legacy dispatch and audit preserve exact IDs and report ambiguous identical rows")

        verify_inboxes(db, patient, clinician, legacy, foreign, clinician_notice, other_notice)

    audit_results(db, audit)
    print("PASS standalone audit uses a read-only transaction and rolls back")


def verify_inboxes(db, patient, clinician, legacy, foreign, clinician_notice, other_notice):
    app = FastAPI()
    app.include_router(clinical_workflows.router)
    app.include_router(dashboard.router)
    app.dependency_overrides[dashboard.get_current_patient] = lambda: patient
    app.dependency_overrides[dashboard.get_current_clinician] = lambda: clinician
    app.dependency_overrides[clinical_workflows.get_current_actor] = lambda: {"role": "PATIENT", "patient_id": patient}
    with TestClient(app) as client, \
         patch.object(clinical_workflows, "get_api_connection", lambda: dashboard_connection(db)), \
         patch.object(dashboard, "get_api_connection", lambda: dashboard_connection(db)):
        def inbox(**params):
            response = client.get("/notifications", params=params)
            assert response.status_code == 200, response.text
            return response.json()

        rows = inbox()
        assert len(rows) == 5 and foreign not in {row["notification_id"] for row in rows}
        contexts = [row["context"] for row in rows if "context" in row]
        assert {row["label"] for row in contexts} == {"Heart Rate", "SpO2"}
        assert len({row["at"] for row in contexts}) == 1
        assert datetime.fromisoformat(contexts[0]["at"]).utcoffset() == timedelta(0)
        assert set(row["notification_id"] for row in inbox(limit=2)) == {row["notification_id"] for row in rows[:2]}
        assert inbox(limit=2, offset=2) == rows[2:4]
        assert client.patch(f"/notifications/{legacy[0]}/read").is_success
        assert len(inbox(unread_only=True)) == 4
        summary = client.get("/patients/me/dashboard").json()["notifications"]
        assert summary["unread_count"] == 4 and {row["notification_id"] for row in summary["recent"]} == {
            row["notification_id"] for row in rows
        }

        app.dependency_overrides[clinical_workflows.get_current_actor] = lambda: {"role": "CLINICIAN", "clinician_id": clinician}
        clinician_rows = inbox()
        assert [row["notification_id"] for row in clinician_rows] == [clinician_notice]
        assert clinician_rows[0]["context"]["original_message"] == "Follow your clinician's measurement instructions."
        clinician_summary = client.get("/clinicians/me/dashboard").json()
        assert clinician_summary["todays_actions"]["unread_notifications"] == 1
        assert client.patch(f"/notifications/{other_notice}/read").status_code == 404
        assert client.patch(f"/notifications/{clinician_notice}/read").is_success
        assert not inbox(unread_only=True)
        assert client.get("/clinicians/me/dashboard").json()["todays_actions"]["unread_notifications"] == 0
    print("PASS scoped patient and clinician inboxes, distinct measurements, authored text, pagination, reads and dashboard counts")


if __name__ == "__main__":
    with fixture_connection() as connection:
        run(connection)
