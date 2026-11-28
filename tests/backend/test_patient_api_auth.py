import unittest

from fastapi.testclient import TestClient

from backend.main import app


class TestPatientAPIAuthentication(unittest.TestCase):
    def test_patient_endpoints_require_authentication(self):
        paths = [
            "/patients/me/monitoring-plan",
            "/patients/me/monitoring-schedules",
            "/patients/me/devices",
            "/patients/me/devices/1/status-history",
        ]

        with TestClient(app) as client:
            for path in paths:
                with self.subTest(path=path):
                    response = client.get(path)

                    self.assertEqual(response.status_code, 401)
                    self.assertEqual(
                        response.json(),
                        {"detail": "Invalid or expired authentication token"},
                    )
                    self.assertEqual(
                        response.headers.get("WWW-Authenticate"),
                        "Bearer",
                    )


if __name__ == "__main__":
    unittest.main()
