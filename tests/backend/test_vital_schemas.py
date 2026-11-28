import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from backend.schemas.vitals import VitalReadingCreate


class VitalReadingSchemaTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)

    def reading(self, vital_type_id=2, **fields):
        payload = {
            "vital_type_id": vital_type_id,
            "recorded_at": self.now,
        }
        payload.update(fields)
        return VitalReadingCreate(**payload)

    def test_valid_manual_reading(self):
        reading = self.reading(numeric_value="72")
        self.assertEqual(reading.source, "MANUAL")
        self.assertIsNone(reading.device_id)

    def test_valid_device_reading(self):
        reading = self.reading(
            source="DEVICE", device_id=1, numeric_value="72"
        )
        self.assertEqual(reading.device_id, 1)

    def test_source_device_association(self):
        invalid = [
            {"source": "DEVICE", "numeric_value": "72"},
            {"source": "MANUAL", "device_id": 1, "numeric_value": "72"},
        ]
        for fields in invalid:
            with self.subTest(fields=fields):
                with self.assertRaises(ValidationError):
                    self.reading(**fields)

    def test_blood_pressure(self):
        reading = self.reading(
            1, blood_pressure={"systolic": 120, "diastolic": 80}
        )
        self.assertEqual(reading.blood_pressure.systolic, 120)

        invalid = [
            {},
            {"blood_pressure": {"systolic": 80, "diastolic": 80}},
            {"blood_pressure": {"systolic": 0, "diastolic": 80}},
            {"blood_pressure": {"systolic": "120", "diastolic": 80}},
            {
                "blood_pressure": {"systolic": 120, "diastolic": 80},
                "numeric_value": "120",
            },
        ]
        for fields in invalid:
            with self.subTest(fields=fields):
                with self.assertRaises(ValidationError):
                    self.reading(1, **fields)

    def test_glucose_requires_exactly_one_value(self):
        self.reading(4, numeric_value="105.50")
        self.reading(4, raw_value="HI")
        self.reading(4, raw_value="LO")

        for fields in ({}, {"numeric_value": "105", "raw_value": "HI"}):
            with self.subTest(fields=fields):
                with self.assertRaises(ValidationError):
                    self.reading(4, **fields)

    def test_spo2_upper_boundary(self):
        self.reading(3, numeric_value="100")
        with self.assertRaises(ValidationError):
            self.reading(3, numeric_value="100.01")

    def test_steps(self):
        detail = {
            "activity_date": self.now.date(),
            "total_steps": 0,
            "completeness_status": "COMPLETE",
        }
        self.reading(8, steps=detail)

        with self.assertRaises(ValidationError):
            self.reading(8)
        with self.assertRaises(ValidationError):
            self.reading(8, steps={**detail, "total_steps": -1})

    def test_sleep_interval(self):
        start = datetime(2026, 11, 26, 22, tzinfo=timezone.utc)
        end = datetime(2026, 11, 27, 6, tzinfo=timezone.utc)
        self.reading(9, sleep={"sleep_start": start, "sleep_end": end})

        invalid = [
            {},
            {"sleep": {"sleep_start": start, "sleep_end": start}},
            {"sleep": {"sleep_start": end, "sleep_end": start}},
            {
                "sleep": {
                    "sleep_start": start.replace(tzinfo=None),
                    "sleep_end": end,
                }
            },
        ]
        for fields in invalid:
            with self.subTest(fields=fields):
                with self.assertRaises(ValidationError):
                    self.reading(9, **fields)

    def test_context_limits(self):
        context = {"context_type": "POSTURE", "context_value": "SEATED"}
        self.reading(numeric_value="72", contexts=[context])

        with self.assertRaises(ValidationError):
            self.reading(numeric_value="72", contexts=[context, context])

        contexts = [
            {"context_type": f"TYPE_{i}", "context_value": "VALUE"}
            for i in range(4)
        ]
        with self.assertRaises(ValidationError):
            self.reading(numeric_value="72", contexts=contexts)

    def test_general_validation(self):
        invalid = [
            {"vital_type_id": 0, "numeric_value": "72"},
            {"vital_type_id": 10, "numeric_value": "72"},
            {"vital_type_id": "2", "numeric_value": "72"},
            {"numeric_value": "0"},
            {"numeric_value": "72", "raw_value": "HI"},
            {"numeric_value": "72", "unexpected_field": True},
            {
                "numeric_value": "72",
                "blood_pressure": {"systolic": 120, "diastolic": 80},
            },
            {
                "numeric_value": "72",
                "recorded_at": self.now.replace(tzinfo=None),
            },
        ]
        for fields in invalid:
            with self.subTest(fields=fields):
                with self.assertRaises(ValidationError):
                    self.reading(**fields)


if __name__ == "__main__":
    unittest.main()
