import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.auth.security import get_current_patient
from backend.main import app


class PatientMonitoringAccessTests(unittest.TestCase):
    def setUp(self):
        previous = app.dependency_overrides.copy()
        self.addCleanup(self.restore_overrides, previous)
        app.dependency_overrides[get_current_patient] = lambda: 1

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def restore_overrides(self, previous):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)

    def mock_database(self, module):
        connection = MagicMock()
        cursor = (
            connection.return_value.__enter__.return_value
            .cursor.return_value.__enter__.return_value
        )
        patcher = patch(
            f"backend.api.{module}.get_api_connection",
            connection,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return cursor

    def assert_patient_query(self, cursor, table, *conditions):
        calls = [
            (" ".join(call.args[0].split()), call.args[1:])
            for call in cursor.execute.call_args_list
        ]

        self.assertIn(
            ("SET LOCAL ROLE vitanex_patient", ()),
            calls,
        )
        self.assertIn(
            ("SELECT set_config('app.patient_id', %s, true)", (("1",),)),
            calls,
        )
        self.assertIn(
            ("SELECT set_config('app.clinician_id', '', true)", ()),
            calls,
        )

        queries = [
            (sql, args) for sql, args in calls
            if f"FROM public.{table}" in sql
        ]
        self.assertEqual(len(queries), 1)
        sql, args = queries[0]
        self.assertEqual(args, ((1,),))
        for condition in conditions:
            self.assertIn(condition, sql)

    def test_active_monitoring_plan(self):
        cursor = self.mock_database("monitoring")
        plan = {"plan_id": 10, "patient_id": 1, "status": "ACTIVE"}
        cursor.fetchone.return_value = plan

        response = self.client.get("/patients/me/monitoring-plan")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), plan)
        self.assert_patient_query(
            cursor, "monitoring_plan",
            "patient_id = %s", "status = 'ACTIVE'",
        )

    def test_no_active_monitoring_plan(self):
        cursor = self.mock_database("monitoring")
        cursor.fetchone.return_value = None

        response = self.client.get("/patients/me/monitoring-plan")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "No active monitoring plan found"},
        )
        self.assert_patient_query(
            cursor, "monitoring_plan",
            "patient_id = %s", "status = 'ACTIVE'",
        )

    def test_monitoring_schedules(self):
        cursor = self.mock_database("monitoring")
        schedules = [{"schedule_id": 20, "plan_id": 10}]
        cursor.fetchall.return_value = schedules

        response = self.client.get("/patients/me/monitoring-schedules")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), schedules)
        self.assert_patient_query(
            cursor, "monitoring_schedule",
            "p.patient_id = %s",
            "p.status = 'ACTIVE'",
            "s.schedule_status = 'ACTIVE'",
            "ORDER BY s.schedule_id",
        )

    def test_patient_devices(self):
        cursor = self.mock_database("devices")
        devices = [{"device_id": 3, "device_name": "Test device"}]
        cursor.fetchall.return_value = devices

        response = self.client.get("/patients/me/devices")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), devices)
        self.assert_patient_query(
            cursor, "device",
            "patient_id = %s", "ORDER BY device_id",
        )


if __name__ == "__main__":
    unittest.main()
