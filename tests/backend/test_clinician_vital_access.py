import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.auth.security import get_current_clinician
from backend.main import app


class ClinicianVitalAuthenticationTests(unittest.TestCase):

    def test_endpoints_require_authentication(self):
        with TestClient(app) as client:
            for path in (
                "/clinicians/patients/1/vitals",
                "/clinicians/patients/1/vitals/1",
            ):
                with self.subTest(path=path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 401)
                    self.assertEqual(
                        response.headers.get("WWW-Authenticate"),
                        "Bearer",
                    )


class ClinicianVitalAccessTests(unittest.TestCase):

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
            "backend.api.vitals.get_api_connection",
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

    def test_assigned_patient_history(self):
        self.cursor.fetchone.return_value = {"patient_id": 1}
        self.cursor.fetchall.return_value = [{"reading_id": 10}]

        response = self.client.get(
            "/clinicians/patients/1/vitals"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["items"],
            [{"reading_id": 10}],
        )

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

    def test_unassigned_patient_history_denied(self):
        self.cursor.fetchone.return_value = None

        response = self.client.get(
            "/clinicians/patients/2/vitals"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Patient not found"},
        )

        self.cursor.fetchall.assert_not_called()

        self.assertFalse(any(
            "FROM public.vital_reading" in sql
            for sql, _ in self.sql_calls()
        ))

    def test_assigned_patient_reading_detail(self):
        self.cursor.fetchone.side_effect = [
            {"patient_id": 1},
            {"reading_id": 10},
        ]

        self.cursor.fetchall.return_value = [
            {"context_type": "POSTURE", "context_value": "SEATED"}
        ]

        response = self.client.get(
            "/clinicians/patients/1/vitals/10"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reading_id"], 10)
        self.assertEqual(
            response.json()["contexts"],
            [{"context_type": "POSTURE", "context_value": "SEATED"}],
        )

    def test_unassigned_patient_detail_denied(self):
        self.cursor.fetchone.return_value = None

        response = self.client.get(
            "/clinicians/patients/2/vitals/10"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Patient not found"},
        )

        self.assertFalse(any(
            "FROM public.vital_reading" in sql
            for sql, _ in self.sql_calls()
        ))

    def test_reading_not_owned_by_requested_patient(self):
        self.cursor.fetchone.side_effect = [
            {"patient_id": 1},
            None,
        ]

        response = self.client.get(
            "/clinicians/patients/1/vitals/99"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"detail": "Vital reading not found"},
        )

        reading_query = next(
            (sql, args) for sql, args in self.sql_calls()
            if "FROM public.vital_reading" in sql
        )

        self.assertIn("vr.patient_id = %s", reading_query[0])
        self.assertIn("vr.reading_id = %s", reading_query[0])
        self.assertEqual(reading_query[1], ((1, 99),))

        self.cursor.fetchall.assert_not_called()

    def test_invalid_pagination_and_filters(self):
        for query in (
            "limit=0",
            "limit=101",
            "vital_type_id=10",
            "cursor=invalid-cursor",
            "vital_type_id=1&measurement_from=2026-12-01",
        ):
            with self.subTest(query=query):
                response = self.client.get(
                    f"/clinicians/patients/1/vitals?{query}"
                )
                self.assertEqual(response.status_code, 422)

        self.connection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
