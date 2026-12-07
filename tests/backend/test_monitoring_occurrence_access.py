import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.auth.security import (
    get_current_patient,
    get_current_clinician,
)
from backend.main import app


PATIENT_OCCURRENCES = "/patients/me/monitoring-occurrences"
PATIENT_ADHERENCE = "/patients/me/monitoring-adherence"

CLINICIAN_OCCURRENCES = (
    "/clinicians/patients/1/monitoring-occurrences"
)
CLINICIAN_ADHERENCE = (
    "/clinicians/patients/1/monitoring-adherence"
)

DATE_RANGE = {
    "from_date": "2026-11-01",
    "to_date": "2026-11-30",
}


class MonitoringOccurrenceAuthenticationTests(unittest.TestCase):

    def test_authentication_required(self):
        with TestClient(app) as client:
            for path in (
                PATIENT_OCCURRENCES,
                PATIENT_ADHERENCE,
                CLINICIAN_OCCURRENCES,
                CLINICIAN_ADHERENCE,
            ):
                with self.subTest(path=path):
                    self.assertEqual(
                        client.get(path).status_code, 401
                    )


class MonitoringOccurrenceAccessTests(unittest.TestCase):

    def setUp(self):
        previous = app.dependency_overrides.copy()
        self.addCleanup(self.restore_overrides, previous)

        app.dependency_overrides[get_current_patient] = lambda: 1
        app.dependency_overrides[get_current_clinician] = lambda: 1

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

        connection = MagicMock()

        self.cursor = (
            connection.return_value.__enter__.return_value
            .cursor.return_value.__enter__.return_value
        )

        patcher = patch(
            "backend.api.monitoring.get_api_connection",
            connection,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def restore_overrides(self, previous):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)

    def occurrence_query(self):
        queries = [
            call.args
            for call in self.cursor.execute.call_args_list
            if "FROM public.scheduled_reading_occurrence"
            in call.args[0]
        ]
        self.assertEqual(len(queries), 1)
        return queries[0]

    def test_patient_occurrence_scope(self):
        self.cursor.fetchall.return_value = [
            {"occurrence_id": 10, "status": "COMPLETED"}
        ]

        response = self.client.get(
            PATIENT_OCCURRENCES,
            params=DATE_RANGE,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["occurrence_id"], 10)

        sql, params = self.occurrence_query()

        self.assertIn("p.patient_id = %s", sql)
        self.assertEqual(params[0], 1)
        self.assertNotIn("matched_reading_id", sql)
        self.assertNotIn("last_evaluated_at", sql)

        self.cursor.execute.assert_any_call(
            "SET LOCAL ROLE vitanex_patient"
        )

    def test_occurrence_filters_and_pagination(self):
        self.cursor.fetchall.return_value = []

        response = self.client.get(
            PATIENT_OCCURRENCES,
            params={
                **DATE_RANGE,
                "status": "MISSED",
                "vital_type_id": 3,
                "limit": 10,
                "offset": 20,
            },
        )

        self.assertEqual(response.status_code, 200)

        sql, params = self.occurrence_query()

        self.assertIn("o.status = %s", sql)
        self.assertIn("s.vital_type_id = %s", sql)
        self.assertIn("LIMIT %s OFFSET %s", sql)
        self.assertEqual(params[:2], (1, 3))
        self.assertEqual(params[4:], ("MISSED", 30, 10, 20))
        self.assertIn("CROSS JOIN LATERAL", sql)
        self.assertIn("AS MATERIALIZED", sql)

    def test_assigned_clinician_occurrences(self):
        self.cursor.fetchone.return_value = {"patient_id": 1}
        self.cursor.fetchall.return_value = [
            {"occurrence_id": 10}
        ]

        response = self.client.get(
            CLINICIAN_OCCURRENCES,
            params=DATE_RANGE,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{"occurrence_id": 10}])

        self.cursor.execute.assert_any_call(
            "SET LOCAL ROLE vitanex_clinician"
        )

        sql, params = self.occurrence_query()
        self.assertIn("p.patient_id = %s", sql)
        self.assertEqual(params[0], 1)

    def test_unassigned_clinician_blocked(self):
        self.cursor.fetchone.return_value = None

        for path in (
            CLINICIAN_OCCURRENCES,
            CLINICIAN_ADHERENCE,
        ):
            with self.subTest(path=path):
                response = self.client.get(
                    path, params=DATE_RANGE
                )
                self.assertEqual(response.status_code, 404)

        queries = [
            call.args[0]
            for call in self.cursor.execute.call_args_list
        ]

        self.assertFalse(any(
            "FROM public.scheduled_reading_occurrence" in sql
            for sql in queries
        ))

    def test_patient_adherence_calculation(self):
        self.cursor.fetchone.return_value = {
            "completed": 8,
            "missed": 2,
            "pending_due": 3,
        }

        response = self.client.get(
            PATIENT_ADHERENCE,
            params=DATE_RANGE,
        )

        self.assertEqual(response.status_code, 200)

        result = response.json()

        self.assertEqual(result["evaluated"], 10)
        self.assertEqual(result["percentage"], 80.0)
        self.assertEqual(result["pending_due"], 3)

        sql, params = self.occurrence_query()

        self.assertIn("o.status <> 'CANCELLED'", sql)
        self.assertIn("o.due_at <= CURRENT_TIMESTAMP", sql)
        self.assertEqual(params[0], 1)

    def test_clinician_adherence_calculation(self):
        self.cursor.fetchone.side_effect = [
            {"patient_id": 1},
            {
                "completed": 3,
                "missed": 1,
                "pending_due": 2,
            },
        ]

        response = self.client.get(
            CLINICIAN_ADHERENCE,
            params=DATE_RANGE,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["evaluated"], 4)
        self.assertEqual(response.json()["percentage"], 75.0)

    def test_empty_adherence(self):
        self.cursor.fetchone.return_value = {
            "completed": 0,
            "missed": 0,
            "pending_due": 0,
        }

        response = self.client.get(
            PATIENT_ADHERENCE,
            params=DATE_RANGE,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["evaluated"], 0)
        self.assertIsNone(response.json()["percentage"])

    def test_invalid_occurrence_parameters(self):
        for params in (
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
            {"status": "INVALID"},
            {"vital_type_id": 10},
            {"from_date": "2026-11-01"},
            {
                "from_date": "2026-11-30",
                "to_date": "2026-11-01",
            },
        ):
            with self.subTest(params=params):
                response = self.client.get(
                    PATIENT_OCCURRENCES,
                    params=params,
                )
                self.assertEqual(response.status_code, 422)

    def test_future_adherence_rejected(self):
        response = self.client.get(
            PATIENT_ADHERENCE,
            params={
                "from_date": "2999-01-01",
                "to_date": "2999-01-02",
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_invalid_patient_id(self):
        for resource in (
            "monitoring-occurrences",
            "monitoring-adherence",
        ):
            response = self.client.get(
                f"/clinicians/patients/0/{resource}",
                params=DATE_RANGE,
            )
            self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
