import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.auth.security import get_current_patient
from backend.main import app


class PatientDeviceAccessTests(unittest.TestCase):
    def setUp(self):
        self.previous_overrides = app.dependency_overrides.copy()
        app.dependency_overrides[get_current_patient] = lambda: 1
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

    def test_owned_device_returns_history(self):
        history = [{"device_event_id": 2, "device_id": 3}]
        self.cursor.fetchone.return_value = {"device_id": 3}
        self.cursor.fetchall.return_value = history

        response = self.client.get(
            "/patients/me/devices/3/status-history?limit=10&offset=2"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), history)

        calls = self.sql_calls()
        ownership = next(
            (sql, args) for sql, args in calls
            if "FROM public.device WHERE" in sql
        )
        self.assertIn("device_id = %s AND patient_id = %s", ownership[0])
        self.assertEqual(ownership[1], ((3, 1),))

        history_query = next(
            (sql, args) for sql, args in calls
            if "FROM public.device_status_history" in sql
        )
        self.assertIn(
            "ORDER BY occurred_at DESC, device_event_id DESC",
            history_query[0],
        )
        self.assertEqual(history_query[1], ((3, 10, 2),))

    def test_device_not_owned_or_not_found_returns_404(self):
        self.cursor.fetchone.return_value = None

        response = self.client.get(
            "/patients/me/devices/4/status-history"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "Device not found"})

        calls = self.sql_calls()
        ownership = next(
            (sql, args) for sql, args in calls
            if "FROM public.device WHERE" in sql
        )
        self.assertIn("device_id = %s AND patient_id = %s", ownership[0])
        self.assertEqual(ownership[1], ((4, 1),))
        self.assertFalse(any(
            "FROM public.device_status_history" in sql
            for sql, _ in calls
        ))
        self.cursor.fetchall.assert_not_called()

    def test_invalid_pagination_returns_422(self):
        for query in ("limit=0", "limit=101", "offset=-1"):
            with self.subTest(query=query):
                response = self.client.get(
                    f"/patients/me/devices/3/status-history?{query}"
                )
                self.assertEqual(response.status_code, 422)

        self.connection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
