from datetime import date, time

import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from psycopg import errors

from backend.auth.security import get_current_clinician
from backend.main import app


class ClinicianMonitoringAuthenticationTests(unittest.TestCase):
    def test_endpoints_require_authentication(self):
        with TestClient(app) as client:
            for resource in ("monitoring-plan", "monitoring-schedules"):
                with self.subTest(resource=resource):
                    response = client.get(
                        f"/clinicians/patients/1/{resource}"
                    )
                    self.assertEqual(response.status_code, 401)


    def test_plan_write_endpoints_require_authentication(self):
        with TestClient(app) as client:
            response = client.post(
                "/clinicians/patients/1/monitoring-plan",
                json={
                    "plan_name": "Monitoring plan",
                    "start_date": "2026-12-07",
                },
            )
            self.assertEqual(response.status_code, 401)

            response = client.patch(
                "/clinicians/patients/1/monitoring-plan/10",
                json={"plan_name": "Updated plan"},
            )
            self.assertEqual(response.status_code, 401)

    def test_plan_history_requires_authentication(self):
        with TestClient(app) as client:
            response = client.get(
                "/clinicians/patients/1/monitoring-plans"
            )
            self.assertEqual(response.status_code, 401)


class ClinicianMonitoringAccessTests(unittest.TestCase):
    def setUp(self):
        previous = app.dependency_overrides.copy()
        self.addCleanup(self.restore_overrides, previous)
        app.dependency_overrides[get_current_clinician] = lambda: 1

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def restore_overrides(self, previous):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)

    def mock_database(self):
        connection = MagicMock()
        cursor = (
            connection.return_value.__enter__.return_value
            .cursor.return_value.__enter__.return_value
        )

        patcher = patch(
            "backend.api.monitoring.get_api_connection",
            connection,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        return cursor

    def sql_calls(self, cursor):
        return [
            (" ".join(call.args[0].split()), call.args[1:])
            for call in cursor.execute.call_args_list
        ]

    def assert_clinician_context(self, cursor, patient_id=1):
        calls = self.sql_calls(cursor)

        self.assertIn(
            ("SET LOCAL ROLE vitanex_clinician", ()),
            calls,
        )
        self.assertIn(
            ("SELECT set_config('app.clinician_id', %s, true)", (("1",),)),
            calls,
        )
        self.assertIn(
            ("SELECT set_config('app.patient_id', '', true)", ()),
            calls,
        )

        assignment_queries = [
            (sql, args) for sql, args in calls
            if "FROM public.patient" in sql
        ]

        self.assertEqual(len(assignment_queries), 1)

        sql, args = assignment_queries[0]

        self.assertIn("patient_id = %s", sql)
        self.assertIn("clinician_id = %s", sql)
        self.assertEqual(args, ((patient_id, 1),))

    def assert_monitoring_query(self, cursor, table, *conditions):
        queries = [
            (sql, args) for sql, args in self.sql_calls(cursor)
            if f"FROM public.{table}" in sql
        ]

        self.assertEqual(len(queries), 1)

        sql, args = queries[0]
        self.assertEqual(args, ((1,),))

        for condition in conditions:
            self.assertIn(condition, sql)

    def test_assigned_patient_monitoring_plan(self):
        cursor = self.mock_database()

        plan = {
            "plan_id": 10,
            "patient_id": 1,
            "clinician_id": 1,
            "status": "ACTIVE",
        }

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            plan,
        ]

        response = self.client.get(
            "/clinicians/patients/1/monitoring-plan"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), plan)

        self.assert_clinician_context(cursor)
        self.assert_monitoring_query(
            cursor,
            "monitoring_plan",
            "patient_id = %s",
            "status = 'ACTIVE'",
        )

    def test_assigned_patient_monitoring_schedules(self):
        cursor = self.mock_database()

        schedules = [
            {
                "schedule_id": 20,
                "plan_id": 10,
                "schedule_status": "ACTIVE",
            }
        ]

        cursor.fetchone.return_value = {"patient_id": 1}
        cursor.fetchall.return_value = schedules

        response = self.client.get(
            "/clinicians/patients/1/monitoring-schedules"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), schedules)

        self.assert_clinician_context(cursor)
        self.assert_monitoring_query(
            cursor,
            "monitoring_schedule",
            "p.patient_id = %s",
            "p.status = 'ACTIVE'",
            "s.schedule_status = 'ACTIVE'",
            "ORDER BY s.schedule_id",
        )

    def test_no_active_monitoring_plan(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            None,
        ]

        response = self.client.get(
            "/clinicians/patients/1/monitoring-plan"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "No active monitoring plan found"},
        )

        self.assert_clinician_context(cursor)

    def test_no_active_monitoring_schedules(self):
        cursor = self.mock_database()

        cursor.fetchone.return_value = {"patient_id": 1}
        cursor.fetchall.return_value = []

        response = self.client.get(
            "/clinicians/patients/1/monitoring-schedules"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

        self.assert_clinician_context(cursor)

    def test_unassigned_patient_plan_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = None

        response = self.client.get(
            "/clinicians/patients/2/monitoring-plan"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Patient not found"},
        )

        self.assert_clinician_context(cursor, patient_id=2)

        self.assertFalse(
            any(
                "FROM public.monitoring_plan" in sql
                for sql, _ in self.sql_calls(cursor)
            )
        )

    def test_unassigned_patient_schedules_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = None

        response = self.client.get(
            "/clinicians/patients/2/monitoring-schedules"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Patient not found"},
        )

        self.assert_clinician_context(cursor, patient_id=2)

        self.assertFalse(
            any(
                "FROM public.monitoring_schedule" in sql
                for sql, _ in self.sql_calls(cursor)
            )
        )

    def test_invalid_patient_ids(self):
        with patch(
            "backend.api.monitoring.get_api_connection"
        ) as connection:

            for resource in ("monitoring-plan", "monitoring-schedules"):
                for patient_id in (0, -1, 9223372036854775808):
                    with self.subTest(
                        resource=resource,
                        patient_id=patient_id,
                    ):
                        response = self.client.get(
                            f"/clinicians/patients/{patient_id}/{resource}"
                        )

                        self.assertEqual(response.status_code, 404)
                        self.assertEqual(
                            response.json(),
                            {"detail": "Patient not found"},
                        )

            connection.assert_not_called()



    def plan_fixture(self, status="ACTIVE"):
        return {
            "plan_id": 10,
            "patient_id": 1,
            "clinician_id": 1,
            "plan_name": "Monitoring plan",
            "start_date": date(2026, 12, 7),
            "end_date": date(2027, 1, 7),
            "status": status,
        }

    def create_payload(self):
        return {
            "plan_name": "Monitoring plan",
            "start_date": "2026-12-07",
            "end_date": "2027-01-07",
        }

    def test_create_monitoring_plan(self):
        cursor = self.mock_database()
        plan = self.plan_fixture()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            plan,
        ]

        response = self.client.post(
            "/clinicians/patients/1/monitoring-plan",
            json=self.create_payload(),
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "ACTIVE")
        self.assertEqual(response.json()["patient_id"], 1)
        self.assertEqual(response.json()["clinician_id"], 1)
        self.assert_clinician_context(cursor)

        inserts = [
            (sql, args)
            for sql, args in self.sql_calls(cursor)
            if "INSERT INTO public.monitoring_plan" in sql
        ]

        self.assertEqual(len(inserts), 1)
        self.assertEqual(
            inserts[0][1],
            ((1, 1, "Monitoring plan",
              date(2026, 12, 7), date(2027, 1, 7)),),
        )

    def test_unassigned_patient_creation_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = None

        response = self.client.post(
            "/clinicians/patients/2/monitoring-plan",
            json=self.create_payload(),
        )

        self.assertEqual(response.status_code, 404)
        self.assert_clinician_context(cursor, patient_id=2)
        self.assertFalse(any(
            "INSERT INTO public.monitoring_plan" in sql
            for sql, _ in self.sql_calls(cursor)
        ))

    def test_creation_ownership_override_rejected(self):
        with patch(
            "backend.api.monitoring.get_api_connection"
        ) as connection:
            response = self.client.post(
                "/clinicians/patients/1/monitoring-plan",
                json={
                    **self.create_payload(),
                    "clinician_id": 2,
                },
            )

            self.assertEqual(response.status_code, 422)
            connection.assert_not_called()

    def test_update_monitoring_plan(self):
        cursor = self.mock_database()
        existing = self.plan_fixture()
        updated = {
            **existing,
            "plan_name": "Updated plan",
        }

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            existing,
            updated,
        ]

        response = self.client.patch(
            "/clinicians/patients/1/monitoring-plan/10",
            json={"plan_name": "Updated plan"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["plan_name"], "Updated plan"
        )
        self.assert_clinician_context(cursor)

        calls = self.sql_calls(cursor)

        self.assertTrue(any(
            "FOR UPDATE" in sql
            and args == ((10, 1, 1),)
            for sql, args in calls
        ))

        updates = [
            (sql, args) for sql, args in calls
            if "UPDATE public.monitoring_plan" in sql
        ]

        self.assertEqual(len(updates), 1)
        self.assertEqual(
            updates[0][1],
            ((
                "Updated plan",
                existing["start_date"],
                existing["end_date"],
                "ACTIVE",
                10, 1, 1,
            ),),
        )

    def test_unassigned_patient_update_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = None

        response = self.client.patch(
            "/clinicians/patients/2/monitoring-plan/10",
            json={"plan_name": "Unauthorized"},
        )

        self.assertEqual(response.status_code, 404)
        self.assert_clinician_context(cursor, patient_id=2)
        self.assertFalse(any(
            "UPDATE public.monitoring_plan" in sql
            for sql, _ in self.sql_calls(cursor)
        ))

    def test_wrong_plan_update_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            None,
        ]

        response = self.client.patch(
            "/clinicians/patients/1/monitoring-plan/99",
            json={"plan_name": "Unauthorized"},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(any(
            "UPDATE public.monitoring_plan" in sql
            for sql, _ in self.sql_calls(cursor)
        ))

    def test_invalid_partial_date_update(self):
        cursor = self.mock_database()
        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
        ]

        response = self.client.patch(
            "/clinicians/patients/1/monitoring-plan/10",
            json={"end_date": "2026-12-01"},
        )

        self.assertEqual(response.status_code, 422)
        self.assertFalse(any(
            "UPDATE public.monitoring_plan" in sql
            for sql, _ in self.sql_calls(cursor)
        ))

    def test_terminal_plan_status_reactivation_denied(self):
        cursor = self.mock_database()

        for status in ("COMPLETED", "CANCELLED"):
            with self.subTest(status=status):
                cursor.reset_mock()
                cursor.fetchone.side_effect = [
                    {"patient_id": 1},
                    self.plan_fixture(status),
                ]

                response = self.client.patch(
                    "/clinicians/patients/1/monitoring-plan/10",
                    json={"status": "ACTIVE"},
                )

                self.assertEqual(response.status_code, 409)
                self.assertFalse(any(
                    "UPDATE public.monitoring_plan" in sql
                    for sql, _ in self.sql_calls(cursor)
                ))

    def test_monitoring_plan_history(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = {"patient_id": 1}

        cursor.fetchall.return_value = [
            self.plan_fixture("ACTIVE"),
            {
                **self.plan_fixture("COMPLETED"),
                "plan_id": 9,
            },
        ]

        response = self.client.get(
            "/clinicians/patients/1/monitoring-plans"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 2)
        self.assertEqual(
            [p["status"] for p in response.json()],
            ["ACTIVE", "COMPLETED"],
        )
        self.assert_clinician_context(cursor)
        self.assert_monitoring_query(
            cursor,
            "monitoring_plan",
            "WHERE p.patient_id = %s",
            "ORDER BY p.start_date DESC, p.plan_id DESC",
        )

    def test_unassigned_patient_history_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = None

        response = self.client.get(
            "/clinicians/patients/2/monitoring-plans"
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(any(
            "FROM public.monitoring_plan" in sql
            for sql, _ in self.sql_calls(cursor)
        ))


    def test_duplicate_active_plan_rejected(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = {"patient_id": 1}

        class DuplicateActivePlan(errors.UniqueViolation):
            @property
            def diag(self):
                return MagicMock(
                    constraint_name="ux_one_active_monitoring_plan"
                )

        def execute(sql, *args):
            if "INSERT INTO public.monitoring_plan" in sql:
                raise DuplicateActivePlan("Duplicate active plan")

        cursor.execute.side_effect = execute

        response = self.client.post(
            "/clinicians/patients/1/monitoring-plan",
            json=self.create_payload(),
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json(),
            {
                "detail":
                    "Patient already has an active monitoring plan"
            },
        )

    def test_invalid_plan_ids_rejected(self):
        with patch(
            "backend.api.monitoring.get_api_connection"
        ) as connection:
            for plan_id in (0, -1, 9223372036854775808):
                with self.subTest(plan_id=plan_id):
                    response = self.client.patch(
                        f"/clinicians/patients/1/monitoring-plan/{plan_id}",
                        json={"plan_name": "Updated plan"},
                    )

                    self.assertEqual(response.status_code, 404)

            connection.assert_not_called()




    def schedule_path(self, patient_id=1, plan_id=10):
        return (
            f"/clinicians/patients/{patient_id}"
            f"/monitoring-plans/{plan_id}/schedules"
        )

    def schedule_payload(self):
        return {
            "vital_type_id": 3,
            "frequency_type": "DAILY",
            "scheduled_time": "09:00",
            "expected_source": "MANUAL",
        }

    def schedule_fixture(self, status="ACTIVE"):
        return {
            "schedule_id": 20,
            "plan_id": 10,
            "vital_type_id": 3,
            "frequency_type": "DAILY",
            "scheduled_time": time(9, 0),
            "days_of_week": None,
            "interval_minutes": None,
            "grace_period_minutes": 30,
            "escalation_delay_minutes": None,
            "expected_source": "MANUAL",
            "device_id": None,
            "schedule_status": status,
        }

    def test_create_monitoring_schedule(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
            self.schedule_fixture(),
        ]

        response = self.client.post(
            self.schedule_path(),
            json=self.schedule_payload(),
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.json()["schedule_status"], "ACTIVE"
        )
        self.assert_clinician_context(cursor)

        calls = self.sql_calls(cursor)

        self.assertTrue(any(
            "FOR UPDATE" in sql
            and args == ((10, 1, 1),)
            for sql, args in calls
        ))

        inserts = [
            (sql, args) for sql, args in calls
            if "INSERT INTO public.monitoring_schedule" in sql
        ]

        self.assertEqual(len(inserts), 1)
        self.assertEqual(
            inserts[0][1],
            ((
                10, 3, "DAILY", time(9, 0),
                None, None, 30, None, "MANUAL", None,
            ),),
        )

    def test_unassigned_schedule_creation_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = None

        response = self.client.post(
            self.schedule_path(patient_id=2),
            json=self.schedule_payload(),
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(any(
            "INSERT INTO public.monitoring_schedule" in sql
            for sql, _ in self.sql_calls(cursor)
        ))

    def test_wrong_schedule_plan_denied(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            None,
        ]

        response = self.client.post(
            self.schedule_path(plan_id=99),
            json=self.schedule_payload(),
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_plan_schedule_creation_denied(self):
        cursor = self.mock_database()

        for status in ("COMPLETED", "CANCELLED"):
            with self.subTest(status=status):
                cursor.reset_mock()

                cursor.fetchone.side_effect = [
                    {"patient_id": 1},
                    self.plan_fixture(status),
                ]

                response = self.client.post(
                    self.schedule_path(),
                    json=self.schedule_payload(),
                )

                self.assertEqual(response.status_code, 409)
                self.assertFalse(any(
                    "INSERT INTO public.monitoring_schedule" in sql
                    for sql, _ in self.sql_calls(cursor)
                ))

    def test_schedule_device_ownership_denied(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
            None,
        ]

        response = self.client.post(
            self.schedule_path(),
            json={
                **self.schedule_payload(),
                "expected_source": "DEVICE",
                "device_id": 2,
            },
        )

        self.assertEqual(response.status_code, 404)

    def test_incompatible_schedule_device_denied(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
            {"device_type": "BP_MONITOR"},
        ]

        response = self.client.post(
            self.schedule_path(),
            json={
                **self.schedule_payload(),
                "expected_source": "DEVICE",
                "device_id": 1,
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_compatible_schedule_device_accepted(self):
        cursor = self.mock_database()

        schedule = {
            **self.schedule_fixture(),
            "expected_source": "DEVICE",
            "device_id": 1,
        }

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
            {"device_type": "PULSE_OXIMETER"},
            schedule,
        ]

        response = self.client.post(
            self.schedule_path(),
            json={
                **self.schedule_payload(),
                "expected_source": "DEVICE",
                "device_id": 1,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["device_id"], 1)

    def test_duplicate_schedule_rejected(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
        ]

        def execute(sql, *args):
            if "INSERT INTO public.monitoring_schedule" in sql:
                raise errors.UniqueViolation("Duplicate schedule")

        cursor.execute.side_effect = execute

        response = self.client.post(
            self.schedule_path(),
            json=self.schedule_payload(),
        )

        self.assertEqual(response.status_code, 409)

    def test_update_monitoring_schedule(self):
        cursor = self.mock_database()

        existing = self.schedule_fixture()

        updated = {
            **existing,
            "grace_period_minutes": 45,
        }

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
            existing,
            existing,
            updated,
        ]

        response = self.client.patch(
            self.schedule_path() + "/20",
            json={"grace_period_minutes": 45},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["grace_period_minutes"], 45
        )

        updates = [
            (sql, args)
            for sql, args in self.sql_calls(cursor)
            if "UPDATE public.monitoring_schedule" in sql
        ]

        self.assertEqual(len(updates), 1)
        self.assertEqual(
            updates[0][1],
            ((
                "DAILY", time(9, 0), None, None,
                45, None, "MANUAL", None,
                "ACTIVE", 20, 10,
            ),),
        )

    def test_unassigned_schedule_update_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = None

        response = self.client.patch(
            self.schedule_path(patient_id=2) + "/20",
            json={"grace_period_minutes": 45},
        )

        self.assertEqual(response.status_code, 404)

    def test_wrong_schedule_update_denied(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
            None,
        ]

        response = self.client.patch(
            self.schedule_path() + "/99",
            json={"grace_period_minutes": 45},
        )

        self.assertEqual(response.status_code, 404)

    def test_invalid_merged_schedule_update(self):
        cursor = self.mock_database()
        existing = self.schedule_fixture()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
            existing,
            existing,
        ]

        response = self.client.patch(
            self.schedule_path() + "/20",
            json={"frequency_type": "INTERVAL"},
        )

        self.assertEqual(response.status_code, 422)
        self.assertFalse(any(
            "UPDATE public.monitoring_schedule" in sql
            for sql, _ in self.sql_calls(cursor)
        ))

    def test_schedule_status_transitions(self):
        cursor = self.mock_database()

        for old, new in (
            ("ACTIVE", "PAUSED"),
            ("PAUSED", "ACTIVE"),
            ("ACTIVE", "ENDED"),
            ("PAUSED", "ENDED"),
        ):
            with self.subTest(old=old, new=new):
                cursor.reset_mock()

                existing = self.schedule_fixture(old)
                updated = self.schedule_fixture(new)

                cursor.fetchone.side_effect = [
                    {"patient_id": 1},
                    self.plan_fixture(),
                    existing,
                    existing,
                    updated,
                ]

                response = self.client.patch(
                    self.schedule_path() + "/20",
                    json={"schedule_status": new},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json()["schedule_status"], new
                )

    def test_ended_schedule_update_denied(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            self.plan_fixture(),
            self.schedule_fixture("ENDED"),
        ]

        response = self.client.patch(
            self.schedule_path() + "/20",
            json={"schedule_status": "ACTIVE"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertFalse(any(
            "UPDATE public.monitoring_schedule" in sql
            for sql, _ in self.sql_calls(cursor)
        ))

    def test_monitoring_plan_schedule_history(self):
        cursor = self.mock_database()

        cursor.fetchone.side_effect = [
            {"patient_id": 1},
            {"plan_id": 10},
        ]

        cursor.fetchall.return_value = [
            self.schedule_fixture("ACTIVE"),
            {
                **self.schedule_fixture("PAUSED"),
                "schedule_id": 21,
            },
            {
                **self.schedule_fixture("ENDED"),
                "schedule_id": 22,
            },
        ]

        response = self.client.get(self.schedule_path())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [s["schedule_status"] for s in response.json()],
            ["ACTIVE", "PAUSED", "ENDED"],
        )

        self.assert_clinician_context(cursor)

        self.assertTrue(any(
            "WHERE s.plan_id = %s" in sql
            and "CASE s.schedule_status" in sql
            and args == ((10,),)
            for sql, args in self.sql_calls(cursor)
        ))

    def test_unassigned_schedule_history_denied(self):
        cursor = self.mock_database()
        cursor.fetchone.return_value = None

        response = self.client.get(
            self.schedule_path(patient_id=2)
        )

        self.assertEqual(response.status_code, 404)

    def test_invalid_schedule_ids_rejected(self):
        with patch(
            "backend.api.monitoring.get_api_connection"
        ) as connection:

            for schedule_id in (0, -1, 9223372036854775808):
                with self.subTest(schedule_id=schedule_id):
                    response = self.client.patch(
                        self.schedule_path() + f"/{schedule_id}",
                        json={"grace_period_minutes": 45},
                    )

                    self.assertEqual(response.status_code, 404)

            connection.assert_not_called()


class ClinicianScheduleAuthenticationTests(unittest.TestCase):

    def test_schedule_endpoints_require_authentication(self):
        base = (
            "/clinicians/patients/1"
            "/monitoring-plans/10/schedules"
        )

        with TestClient(app) as client:
            response = client.get(base)
            self.assertEqual(response.status_code, 401)

            response = client.post(
                base,
                json={
                    "vital_type_id": 3,
                    "frequency_type": "DAILY",
                    "scheduled_time": "09:00",
                    "expected_source": "MANUAL",
                },
            )
            self.assertEqual(response.status_code, 401)

            response = client.patch(
                base + "/20",
                json={"grace_period_minutes": 45},
            )
            self.assertEqual(response.status_code, 401)



if __name__ == "__main__":
    unittest.main()
