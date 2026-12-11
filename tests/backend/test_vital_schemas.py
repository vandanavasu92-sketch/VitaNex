import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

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

    def test_scalar_measurement_boundaries_for_both_sources(self):
        limits = {2: (20, 300), 3: (1, 100), 4: (10, 1000),
                  5: (25, 45), 6: (1, 500), 7: (1, 100)}
        for vital, (minimum, maximum) in limits.items():
            for source in ({"source": "MANUAL"}, {"source": "DEVICE", "device_id": 1}):
                for value in (minimum, maximum, Decimal(minimum) + Decimal("0.01")):
                    with self.subTest(vital=vital, value=value, source=source):
                        self.reading(vital, numeric_value=value, **source)
                for value in (Decimal(minimum) - Decimal("0.01"), Decimal(maximum) + Decimal("0.01"),
                              None, "", 0, -1, float("nan"), float("inf"), float("-inf"),
                              Decimal(minimum) + Decimal("0.001")):
                    with self.subTest(vital=vital, value=value, source=source):
                        with self.assertRaises(ValidationError):
                            self.reading(vital, numeric_value=value, **source)
        with self.assertRaises(ValidationError):
            self.reading(2, numeric_value=500)

    def test_structured_measurement_boundaries(self):
        for systolic, diastolic in ((40, 20), (300, 200), (185, 95), (190, 96)):
            self.reading(1, blood_pressure={"systolic": systolic, "diastolic": diastolic})
        for systolic, diastolic in ((39, 20), (301, 80), (120, 19), (260, 201), (40, 40), (120.5, 80)):
            with self.subTest(systolic=systolic, diastolic=diastolic), self.assertRaises(ValidationError):
                self.reading(1, blood_pressure={"systolic": systolic, "diastolic": diastolic})

        today = self.now.date()
        base = {"activity_date": today, "completeness_status": "COMPLETE"}
        for steps in (0, 100000):
            self.reading(8, steps={**base, "total_steps": steps})
        for steps in (-1, 0.5, 100001, None):
            with self.subTest(steps=steps), self.assertRaises(ValidationError):
                self.reading(8, steps={**base, "total_steps": steps})
        local_ahead = timezone(timedelta(hours=14))
        local_now = datetime.combine(today, datetime.min.time(), timezone.utc)
        with self.assertRaises(ValidationError):
            self.reading(8, steps={**base, "total_steps": 1,
                                  "activity_date": (local_now.astimezone(local_ahead) + timedelta(hours=12)).date()})

        end = self.now - timedelta(seconds=1)
        for seconds in (60, 86400):
            self.reading(9, sleep={"sleep_start": end - timedelta(seconds=seconds), "sleep_end": end})
        for seconds in (0, 59.999999, 86400.000001, -1):
            with self.subTest(seconds=seconds), self.assertRaises(ValidationError):
                self.reading(9, sleep={"sleep_start": end - timedelta(seconds=seconds), "sleep_end": end})
        with self.assertRaises(ValidationError):
            self.reading(9, sleep={"sleep_start": end, "sleep_end": end + timedelta(minutes=1)})
        self.reading(9, sleep={"sleep_start": "2026-11-01T01:30:00-04:00",
                               "sleep_end": "2026-11-01T01:30:00-05:00"})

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

    def test_sleep_timestamp_utc_overflow(self):
        for start, end in (
            ("0001-01-01T00:00:00+14:00", "0001-01-01T01:00:00+14:00"),
            ("9999-12-31T22:00:00+00:00", "9999-12-31T23:00:00-14:00"),
        ):
            with self.subTest(start=start, end=end):
                with self.assertRaisesRegex(ValidationError, "supported UTC datetime range"):
                    self.reading(9, sleep={"sleep_start": start, "sleep_end": end})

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
