import unittest
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from unittest.mock import Mock

from backend.services.alert_engine import _evaluate_rule


class AlertEngineTests(unittest.TestCase):

    def setUp(self):
        self.cur = Mock()

        self.reading = {
            "reading_id": 1,
            "patient_id": 1,
            "vital_type_id": 2,
            "numeric_value": Decimal("120"),
            "recorded_at": datetime(
                2026, 12, 1, 12, 0, tzinfo=timezone.utc
            ),
            "systolic": None,
            "diastolic": None,
        }

        self.rule = {
            "rule_type": "THRESHOLD",
            "measured_component": None,
            "context_type": None,
            "context_value": None,
            "low_limit": Decimal("50"),
            "high_limit": Decimal("110"),
            "rule_parameters": None,
            "evaluation_window": None,
        }

    def recent_values(self, values):
        self.cur.fetchall.return_value = [
            {
                "numeric_value": Decimal(str(value)),
                "systolic": None,
                "diastolic": None,
            }
            for value in values
        ]

    # Threshold rules

    def test_threshold_above_upper_limit(self):
        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[0], "THRESHOLD")
        self.assertEqual(result[1], Decimal("120"))

    def test_threshold_below_lower_limit(self):
        self.reading["numeric_value"] = Decimal("45")

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[0], "THRESHOLD")

    def test_threshold_within_limits(self):
        self.reading["numeric_value"] = Decimal("80")

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    def test_threshold_equal_to_limits(self):
        for value in ("50", "110"):
            with self.subTest(value=value):
                self.reading["numeric_value"] = Decimal(value)

                self.assertIsNone(
                    _evaluate_rule(
                        self.cur, self.reading, self.rule
                    )
                )

    # Blood pressure component selection

    def test_blood_pressure_systolic(self):
        self.reading.update({
            "vital_type_id": 1,
            "numeric_value": None,
            "systolic": 150,
            "diastolic": 80,
        })

        self.rule.update({
            "measured_component": "SYSTOLIC",
            "low_limit": None,
            "high_limit": Decimal("140"),
        })

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[1], Decimal("150"))

    def test_blood_pressure_diastolic(self):
        self.reading.update({
            "vital_type_id": 1,
            "numeric_value": None,
            "systolic": 150,
            "diastolic": 95,
        })

        self.rule.update({
            "measured_component": "DIASTOLIC",
            "low_limit": None,
            "high_limit": Decimal("90"),
        })

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[1], Decimal("95"))

    # Trend consecutive rules

    def configure_trend(self, direction="ABOVE"):
        self.rule.update({
            "rule_type": "TREND_CONSECUTIVE",
            "low_limit": None,
            "high_limit": None,
            "rule_parameters": {
                "direction": direction,
                "threshold": "110",
                "count": 3,
            },
            "evaluation_window": timedelta(hours=24),
        })

    def test_trend_consecutive_above(self):
        self.configure_trend()
        self.recent_values([120, 118, 115])

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[0], "TREND")
        self.assertEqual(result[3]["count"], 3)

        self.cur.execute.assert_called_once()

        query, params = self.cur.execute.call_args.args

        self.assertIn("quality_status='VALID'", query)

        self.assertEqual(params, (
            1,
            2,
            self.reading["recorded_at"],
            self.reading["recorded_at"] - timedelta(hours=24),
            3,
        ))

    def test_trend_insufficient_readings(self):
        self.configure_trend()
        self.recent_values([120, 118])

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    def test_trend_interrupted_sequence(self):
        self.configure_trend()
        self.recent_values([120, 100, 115])

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    def test_trend_consecutive_below(self):
        self.configure_trend(direction="BELOW")

        self.reading["numeric_value"] = Decimal("50")
        self.rule["rule_parameters"]["threshold"] = "55"

        self.recent_values([50, 52, 53])

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[0], "TREND")
        self.assertEqual(result[3]["direction"], "BELOW")

    # Baseline deviation rules

    def configure_baseline(self, direction="ABOVE"):
        self.rule.update({
            "rule_type": "BASELINE_DEVIATION",
            "low_limit": None,
            "high_limit": None,
            "rule_parameters": {
                "direction": direction,
                "deviation_percent": "25",
            },
            "evaluation_window": timedelta(days=7),
        })

    def test_baseline_deviation_above(self):
        self.configure_baseline()

        self.reading["numeric_value"] = Decimal("130")
        self.cur.fetchone.return_value = {
            "baseline": Decimal("100")
        }

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[0], "BASELINE")
        self.assertEqual(result[2], Decimal("100"))

        self.assertEqual(
            Decimal(result[3]["deviation_percent"]),
            Decimal("30"),
        )

    def test_baseline_deviation_below(self):
        self.configure_baseline(direction="BELOW")

        self.reading["numeric_value"] = Decimal("70")
        self.cur.fetchone.return_value = {
            "baseline": Decimal("100")
        }

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[0], "BASELINE")

    def test_baseline_deviation_below_required_percentage(self):
        self.configure_baseline()

        self.reading["numeric_value"] = Decimal("110")
        self.cur.fetchone.return_value = {
            "baseline": Decimal("100")
        }

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    def test_baseline_wrong_direction(self):
        self.configure_baseline(direction="ABOVE")

        self.reading["numeric_value"] = Decimal("60")
        self.cur.fetchone.return_value = {
            "baseline": Decimal("100")
        }

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    def test_baseline_missing_or_zero(self):
        self.configure_baseline()

        for baseline in (None, Decimal("0")):
            with self.subTest(baseline=baseline):
                self.cur.fetchone.return_value = {
                    "baseline": baseline
                }

                self.assertIsNone(
                    _evaluate_rule(
                        self.cur, self.reading, self.rule
                    )
                )

    # Persistence rules

    def configure_persistence(self):
        self.rule.update({
            "rule_type": "PERSISTENCE",
            "low_limit": None,
            "high_limit": None,
            "rule_parameters": {
                "direction": "ABOVE",
                "threshold": "115",
                "count": 4,
            },
            "evaluation_window": timedelta(hours=6),
        })

    def test_persistence_matching_readings(self):
        self.configure_persistence()
        self.recent_values([120, 125, 118, 121])

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[0], "PERSISTENCE")
        self.assertEqual(result[3]["count"], 4)

    def test_persistence_insufficient_readings(self):
        self.configure_persistence()
        self.recent_values([120, 125, 118])

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    def test_persistence_interrupted_sequence(self):
        self.configure_persistence()
        self.recent_values([120, 110, 118, 121])

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    # Measurement context

    def test_matching_context(self):
        self.rule.update({
            "context_type": "ACTIVITY_STATE",
            "context_value": "RESTING",
        })

        self.cur.fetchone.return_value = {"matched": 1}

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)

    def test_non_matching_context(self):
        self.rule.update({
            "context_type": "ACTIVITY_STATE",
            "context_value": "RESTING",
        })

        self.cur.fetchone.return_value = None

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    def test_missing_numeric_measurement(self):
        self.reading["numeric_value"] = None

        self.assertIsNone(
            _evaluate_rule(self.cur, self.reading, self.rule)
        )

    # JSONB threshold precedence

    def test_explicit_json_threshold_takes_precedence(self):
        self.configure_trend()

        self.rule["high_limit"] = Decimal("150")

        self.recent_values([120, 118, 115])

        result = _evaluate_rule(
            self.cur, self.reading, self.rule
        )

        self.assertIsNotNone(result)
        self.assertEqual(result[3]["threshold"], "110")


if __name__ == "__main__":
    unittest.main()