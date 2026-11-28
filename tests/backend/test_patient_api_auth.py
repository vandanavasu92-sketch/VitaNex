import unittest

from fastapi.testclient import TestClient

from backend.main import app


class TestPatientAPIAuthentication(unittest.TestCase):
    def test_patient_endpoints_require_authentication(self):
        endpoints = [
            ("GET", "/patients/me/monitoring-plan"),
            ("GET", "/patients/me/monitoring-schedules"),
            ("GET", "/patients/me/devices"),
            ("GET", "/patients/me/devices/1/status-history"),
            ("POST", "/patients/me/vitals"),
            ("GET", "/patients/me/vitals"),
            ("GET", "/patients/me/vitals/1"),
        ]

        with TestClient(app) as client:
            for method, path in endpoints:
                with self.subTest(method=method, path=path):
                    kwargs = {"json": {}} if method == "POST" else {}
                    response = client.request(method, path, **kwargs)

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
