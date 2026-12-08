"""Verify the monitoring lifecycle in an isolated integration database."""

import os
from datetime import datetime, timedelta, timezone
from getpass import getpass

from integration_support import session, require


def run(s):
    from backend.services.occurrence_worker import (
        generate_scheduled_occurrences,
        evaluate_scheduled_occurrences,
    )
    from backend.services.notification_worker import (
        create_reading_overdue_notifications,
        dispatch_pending_notifications,
    )

    from backend.services.worker_db import worker_connection

    # Verify the worker target before creating any test fixtures.
    with worker_connection() as (conn, cur):
        cur.execute(
            "SELECT current_database() AS database_name, "
            "session_user AS login_role, "
            "current_user AS active_role"
        )

        identity = cur.fetchone()

        require(
            identity["database_name"] == os.environ["DB_NAME"]
            and identity["login_role"] == os.environ["DB_WORKER_USER"]
            and identity["active_role"] == "vitanex_service",
            "Unexpected worker database or role configuration",
        )

    print("PASS: Worker connection safety validation")

    s.fixture()

    today = datetime.now(timezone.utc).date()
    base = f"/clinicians/patients/{s.p1}"
    patient = "/patients/me"

    def occurrences():
        return s.rows(
            """
            SELECT occurrence_id, due_at, grace_deadline_at,
                   status, matched_reading_id, missed_at
            FROM scheduled_reading_occurrence
            WHERE schedule_id = %s
            ORDER BY occurrence_id
            """,
            (s.schedule,),
        )

    def plan_creation():
        body = {
            "plan_name": "Monitoring lifecycle validation",
            "start_date": (today - timedelta(days=1)).isoformat(),
            "end_date": (today + timedelta(days=5)).isoformat(),
        }

        s.call(
            "POST", base + "/monitoring-plan",
            s.other_ct, 404, json=body,
        )

        plan = s.call(
            "POST", base + "/monitoring-plan",
            s.ct, 201, json=body,
        )

        s.plan = plan["plan_id"]

        s.call(
            "POST", base + "/monitoring-plan",
            s.ct, 409, json=body,
        )

        visible = s.call(
            "GET", patient + "/monitoring-plan", s.pt1,
        )

        require(
            visible["plan_id"] == s.plan,
            "Patient plan mismatch",
        )

        s.call(
            "GET", patient + "/monitoring-plan", s.pt2, 404,
        )

    def schedule_creation():
        path = base + f"/monitoring-plans/{s.plan}/schedules"

        body = {
            "vital_type_id": 3,
            "frequency_type": "DAILY",
            "scheduled_time": "09:00:00",
            "grace_period_minutes": 30,
            "escalation_delay_minutes": 30,
            "expected_source": "MANUAL",
        }

        s.call("POST", path, s.other_ct, 404, json=body)

        schedule = s.call(
            "POST", path, s.ct, 201, json=body,
        )

        s.schedule = schedule["schedule_id"]

        s.call("POST", path, s.ct, 409, json=body)

        invalid = dict(body, frequency_type="INTERVAL")

        s.call("POST", path, s.ct, 422, json=invalid)

        visible = s.call(
            "GET", patient + "/monitoring-schedules", s.pt1,
        )

        require(
            any(r["schedule_id"] == s.schedule for r in visible),
            "Patient cannot see assigned schedule",
        )

        require(
            not s.call(
                "GET", patient + "/monitoring-schedules", s.pt2,
            ),
            "Schedule isolation failed",
        )

    def occurrence_generation():
        generate_scheduled_occurrences()

        first = occurrences()

        require(bool(first), "No occurrences generated")
        require(
            all(r["status"] == "PENDING" for r in first),
            "Unexpected initial occurrence status",
        )

        generate_scheduled_occurrences()

        require(
            occurrences() == first,
            "Repeated generation changed existing occurrences",
        )

    def schedule_modification():
        path = (
            base + f"/monitoring-plans/{s.plan}"
            + f"/schedules/{s.schedule}"
        )

        body = {"grace_period_minutes": 45}

        s.call("PATCH", path, s.other_ct, 404, json=body)

        updated = s.call(
            "PATCH", path, s.ct, json=body,
        )

        require(
            updated["grace_period_minutes"] == 45,
            "Schedule update failed",
        )

        generate_scheduled_occurrences()

        rows = occurrences()

        require(
            any(r["status"] == "CANCELLED" for r in rows),
            "Old occurrences were not cancelled",
        )

        require(
            any(r["status"] == "PENDING" for r in rows),
            "Replacement occurrences were not generated",
        )

        for status in ("PENDING", "CANCELLED"):
            params = {"status": status, "vital_type_id": 3}

            p = s.call(
                "GET", patient + "/monitoring-occurrences",
                s.pt1, params=params,
            )

            c = s.call(
                "GET", base + "/monitoring-occurrences",
                s.ct, params=params,
            )

            require(
                bool(p) and p == c,
                f"{status} occurrence mismatch",
            )

    def late_reconciliation():
        # Simulate a historical overdue occurrence.
        slot = s.one(
            """
            INSERT INTO scheduled_reading_occurrence (
                schedule_id, due_at, grace_deadline_at,
                status, expected_source, escalation_delay_minutes
            )
            VALUES (
                %s, now() - interval '3 hours',
                now() - interval '135 minutes',
                'PENDING', 'MANUAL', 30
            )
            RETURNING occurrence_id, due_at, grace_deadline_at
            """,
            (s.schedule,),
        )

        s.occ = slot["occurrence_id"]

        def state():
            return s.one(
                """
                SELECT status, matched_reading_id, missed_at
                FROM scheduled_reading_occurrence
                WHERE occurrence_id = %s
                """,
                (s.occ,),
            )

        evaluate_scheduled_occurrences()

        require(
            state()["status"] == "MISSED",
            "Overdue occurrence was not marked missed",
        )

        created = create_reading_overdue_notifications()

        require(
            created == {
                "patient_overdue_notifications": 1,
                "clinician_escalations": 1,
            },
            f"Unexpected notification counts: {created}",
        )

        require(
            not any(create_reading_overdue_notifications().values()),
            "Duplicate overdue notifications generated",
        )

        require(
            dispatch_pending_notifications() == 2,
            "Notification dispatch count mismatch",
        )

        s.reading(98, minutes=1)
        evaluate_scheduled_occurrences()

        require(
            state()["status"] == "MISSED",
            "Out-of-window reading incorrectly matched",
        )

        recorded = slot["due_at"] + (
            slot["grace_deadline_at"] - slot["due_at"]
        ) / 2

        s.late = s.reading(
            98, recorded_at=recorded.isoformat(),
        )

        evaluate_scheduled_occurrences()

        result = state()

        require(
            result["status"] == "COMPLETED"
            and result["matched_reading_id"] == s.late
            and result["missed_at"] is not None,
            "Late reading reconciliation failed",
        )

        evaluate_scheduled_occurrences()

        require(
            state() == result,
            "Repeated evaluation changed completed occurrence",
        )

        require(
            not any(create_reading_overdue_notifications().values()),
            "Unexpected additional overdue notifications",
        )

    def adherence_and_security():
        p = s.call(
            "GET", patient + "/monitoring-adherence", s.pt1,
        )

        c = s.call(
            "GET", base + "/monitoring-adherence", s.ct,
        )

        require(p == c, "Patient and clinician adherence differ")

        require(
            p["completed"] == 1
            and p["missed"] == 0
            and p["evaluated"] == 1
            and p["percentage"] == 100.0,
            f"Unexpected adherence: {p}",
        )

        require(
            s.dashboard()["adherence"] == p,
            "Dashboard adherence mismatch",
        )

        for endpoint in (
            "/monitoring-occurrences",
            "/monitoring-adherence",
        ):
            s.call("GET", base + endpoint, s.other_ct, 404)
            s.call("GET", patient + endpoint, s.ct, 401)
            s.call("GET", patient + endpoint, expected=401)

        require(
            not s.call(
                "GET", patient + "/monitoring-occurrences", s.pt2,
            ),
            "Cross-patient occurrence isolation failed",
        )

    def plan_completion():
        updated = s.call(
            "PATCH", base + f"/monitoring-plan/{s.plan}",
            s.ct, json={"status": "COMPLETED"},
        )

        require(
            updated["status"] == "COMPLETED",
            "Plan completion failed",
        )

        s.call(
            "GET", patient + "/monitoring-plan", s.pt1, 404,
        )

        require(
            not s.call(
                "GET", patient + "/monitoring-schedules", s.pt1,
            ),
            "Completed plan still exposes active schedules",
        )

        rows = occurrences()

        require(
            not any(r["status"] == "PENDING" for r in rows),
            "Pending occurrences remain after plan completion",
        )

        require(
            any(
                r["occurrence_id"] == s.occ
                and r["status"] == "COMPLETED"
                and r["matched_reading_id"] == s.late
                for r in rows
            ),
            "Completed occurrence history was not preserved",
        )

        require(
            any(r["status"] == "CANCELLED" for r in rows),
            "Cancelled occurrence history was not preserved",
        )

    s.step("L01 Monitoring plan creation and isolation", plan_creation)
    s.step("L02 Schedule creation and validation", schedule_creation)
    s.step("L03 Occurrence generation and idempotency", occurrence_generation)
    s.step("L04 Schedule modification and cancellation", schedule_modification)
    s.step("L05 Missed readings and late reconciliation", late_reconciliation)
    s.step("L06 Adherence consistency and security", adherence_and_security)
    s.step("L07 Plan completion and history preservation", plan_completion)


def main():
    from dotenv import load_dotenv

    load_dotenv(override=False)

    require(
        os.getenv("DB_HOST") in ("localhost", "127.0.0.1", "::1")
        and os.getenv("DB_NAME", "").startswith(
            "vitanex_integration_test_"
        ),
        "Refusing non-isolated database",
    )

    require(
        bool(os.getenv("DB_WORKER_USER")),
        "Missing worker username",
    )

    if not os.getenv("DB_WORKER_PASSWORD"):
        os.environ["DB_WORKER_PASSWORD"] = getpass(
            "Database worker password: "
        )

    with session() as suite:
        run(suite)


if __name__ == "__main__":
    main()
