import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.auth.security import get_current_clinician
from backend.main import app


class ClinicianDeviceAuthenticationTests(unittest.TestCase):

    def test_endpoints_require_authentication(self):
        with TestClient(app) as client:
            for path in (
                "/clinicians/patients/1/devices",
                "/clinicians/patients/1/devices/1/status-history",
            ):
                with self.subTest(path=path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 401)
                    self.assertEqual(
                        response.headers.get("WWW-Authenticate"),
                        "Bearer",
                    )


class ClinicianDeviceAccessTests(unittest.TestCase):

    def setUp(self):
        self.previous_overrides = app.dependency_overrides.copy()
        app.dependency_overrides[get_current_clinician] = lambda: 1
        self.addCleanup(self.restore_overrides)

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

        self.connection = MagicMock()
        self.cursor = (
            self.connection.return_value.__enter__.return_value
            .cursor.return_value.__enter__.return_value
        )

        self.patcher = patch(
            "backend.api.devices.get_api_connection",
            self.connection,
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def restore_overrides(self):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self.previous_overrides)

    def sql_calls(self):
        return [
            (" ".join(call.args[0].split()), call.args[1:])
            for call in self.cursor.execute.call_args_list
        ]

    def test_assigned_patient_devices(self):
        self.cursor.fetchone.return_value = {"patient_id": 1}
        self.cursor.fetchall.return_value = [{"device_id": 3}]

        response = self.client.get(
            "/clinicians/patients/1/devices"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{"device_id": 3}])

        calls = self.sql_calls()

        self.assertTrue(any(
            sql == "SET LOCAL ROLE vitanex_clinician"
            for sql, _ in calls
        ))

        assignment = next(
            (sql, args) for sql, args in calls
            if "FROM public.patient" in sql
        )

        self.assertIn("patient_id = %s", assignment[0])
        self.assertIn("clinician_id = %s", assignment[0])
        self.assertEqual(assignment[1], ((1, 1),))

        device_query = next(
            (sql, args) for sql, args in calls
            if "FROM public.device " in sql
        )

        self.assertIn("patient_id = %s", device_query[0])
        self.assertEqual(device_query[1], ((1,),))

    def test_unassigned_patient_devices_denied(self):
        self.cursor.fetchone.return_value = None

        response = self.client.get(
            "/clinicians/patients/2/devices"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Patient not found"},
        )

        self.cursor.fetchall.assert_not_called()

        self.assertFalse(any(
            "FROM public.device " in sql
            for sql, _ in self.sql_calls()
        ))

    def test_assigned_patient_device_history(self):
        self.cursor.fetchone.side_effect = [
            {"patient_id": 1},
            {"device_id": 3},
        ]

        self.cursor.fetchall.return_value = [
            {"device_event_id": 2, "device_id": 3}
        ]

        response = self.client.get(
            "/clinicians/patients/1/devices/3/status-history",
            params={"limit": 10, "offset": 2},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            [{"device_event_id": 2, "device_id": 3}],
        )

        calls = self.sql_calls()

        ownership = next(
            (sql, args) for sql, args in calls
            if "FROM public.device WHERE" in sql
        )

        self.assertIn(
            "device_id = %s AND patient_id = %s",
            ownership[0],
        )
        self.assertEqual(ownership[1], ((3, 1),))

        history = next(
            (sql, args) for sql, args in calls
            if "FROM public.device_status_history" in sql
        )

        self.assertIn(
            "ORDER BY occurred_at DESC, device_event_id DESC",
            history[0],
        )
        self.assertEqual(history[1], ((3, 10, 2),))

    def test_unassigned_patient_history_denied(self):
        self.cursor.fetchone.return_value = None

        response = self.client.get(
            "/clinicians/patients/2/devices/3/status-history"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Patient not found"},
        )

        self.cursor.fetchall.assert_not_called()

        self.assertFalse(any(
            "FROM public.device" in sql
            for sql, _ in self.sql_calls()
        ))

    def test_device_not_owned_by_requested_patient(self):
        self.cursor.fetchone.side_effect = [
            {"patient_id": 1},
            None,
        ]

        response = self.client.get(
            "/clinicians/patients/1/devices/99/status-history"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Device not found"},
        )

        self.cursor.fetchall.assert_not_called()

        self.assertFalse(any(
            "FROM public.device_status_history" in sql
            for sql, _ in self.sql_calls()
        ))

    def test_invalid_pagination(self):
        for params in (
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
        ):
            with self.subTest(params=params):
                response = self.client.get(
                    "/clinicians/patients/1/devices/3/status-history",
                    params=params,
                )

                self.assertEqual(response.status_code, 422)

        self.connection.assert_not_called()

    def test_invalid_device_ids(self):
        for device_id in (0, -1, 9223372036854775808):
            with self.subTest(device_id=device_id):
                response = self.client.get(
                    f"/clinicians/patients/1/devices/{device_id}/status-history"
                )

                self.assertEqual(response.status_code, 404)

        self.connection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
