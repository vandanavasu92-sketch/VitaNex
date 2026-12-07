import unittest
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pydantic import ValidationError

from backend.schemas.clinical import (
    AlertStatusChange,
    ClinicalReviewCreate,
    ClinicalNoteCreate,
    FollowUpCreate,
    FollowUpUpdate,
    AlertRuleCreate,
    AlertRuleUpdate,
)

class ClinicalSchemaTests(unittest.TestCase):
    def test_alert_transition_payload(self):
        self.assertEqual(AlertStatusChange(new_status='ACKNOWLEDGED').new_status, 'ACKNOWLEDGED')
        with self.assertRaises(ValidationError):
            AlertStatusChange(new_status='NEW')

    def test_review_outcome_is_constrained(self):
        self.assertEqual(ClinicalReviewCreate(review_outcome='FALSE_ALARM').review_outcome, 'FALSE_ALARM')
        with self.assertRaises(ValidationError):
            ClinicalReviewCreate(review_outcome='MAYBE')

    def test_note_requires_text(self):
        self.assertEqual(ClinicalNoteCreate(note_type='GENERAL', note_text='Reviewed').note_text, 'Reviewed')
        with self.assertRaises(ValidationError):
            ClinicalNoteCreate(note_type='GENERAL', note_text='')

    def test_followup_requires_due_date(self):
        body = FollowUpCreate(patient_id=10, followup_type='REMEASURE', description='Repeat BP', due_at=datetime.now(timezone.utc))
        self.assertEqual(body.patient_id, 10)

    def test_followup_patch_rejects_unknown_status(self):
        with self.assertRaises(ValidationError):
            FollowUpUpdate(status='IN_PROGRESS')

class AlertRuleSchemaTests(unittest.TestCase):

    def setUp(self):
        self.threshold_payload = {
            "plan_id": 1,
            "vital_type_id": 2,
            "rule_type": "THRESHOLD",
            "low_limit": 50,
            "high_limit": 110,
            "severity": "HIGH",
            "enabled": False,
        }

    def create_rule(self, **changes):
        payload = {
            **self.threshold_payload,
            **changes,
        }
        return AlertRuleCreate.model_validate(payload)

    # Valid rule configurations

    def test_valid_threshold_rule(self):
        rule = self.create_rule()

        self.assertEqual(rule.rule_type, "THRESHOLD")
        self.assertEqual(rule.low_limit, Decimal("50"))
        self.assertEqual(rule.high_limit, Decimal("110"))
        self.assertFalse(rule.enabled)

    def test_valid_single_limit_threshold(self):
        rule = self.create_rule(low_limit=None)

        self.assertIsNone(rule.low_limit)
        self.assertEqual(rule.high_limit, Decimal("110"))

    def test_valid_blood_pressure_components(self):
        for component in ("SYSTOLIC", "DIASTOLIC"):
            with self.subTest(component=component):
                rule = self.create_rule(
                    vital_type_id=1,
                    measured_component=component,
                )

                self.assertEqual(
                    rule.measured_component,
                    component,
                )

    def test_valid_trend_rule(self):
        rule = self.create_rule(
            rule_type="TREND_CONSECUTIVE",
            low_limit=None,
            high_limit=None,
            rule_parameters={
                "direction": "ABOVE",
                "threshold": 110,
                "count": 3,
            },
            evaluation_window="PT24H",
        )

        self.assertEqual(
            rule.rule_parameters["threshold"], "110"
        )
        self.assertEqual(
            rule.rule_parameters["count"], 3
        )
        self.assertEqual(
            rule.evaluation_window, timedelta(days=1)
        )

    def test_valid_baseline_rule(self):
        rule = self.create_rule(
            rule_type="BASELINE_DEVIATION",
            low_limit=None,
            high_limit=None,
            rule_parameters={
                "direction": "ABOVE",
                "deviation_percent": 30,
            },
            evaluation_window="P7D",
        )

        self.assertEqual(
            rule.rule_parameters["deviation_percent"],
            "30",
        )
        self.assertEqual(
            rule.evaluation_window, timedelta(days=7)
        )

    def test_valid_persistence_rule(self):
        rule = self.create_rule(
            rule_type="PERSISTENCE",
            low_limit=None,
            high_limit=None,
            rule_parameters={
                "direction": "ABOVE",
                "threshold": 115,
                "count": 4,
            },
            evaluation_window="PT6H",
        )

        self.assertEqual(
            rule.rule_parameters["count"], 4
        )
        self.assertEqual(
            rule.evaluation_window, timedelta(hours=6)
        )

    # Invalid measurement configurations

    def test_informational_vitals_rejected(self):
        for vital_id in (8, 9):
            with self.subTest(vital_id=vital_id):
                with self.assertRaises(ValidationError):
                    self.create_rule(vital_type_id=vital_id)

    def test_blood_pressure_requires_component(self):
        with self.assertRaises(ValidationError):
            self.create_rule(vital_type_id=1)

    def test_non_blood_pressure_rejects_component(self):
        with self.assertRaises(ValidationError):
            self.create_rule(
                measured_component="SYSTOLIC"
            )

    def test_invalid_plan_id(self):
        with self.assertRaises(ValidationError):
            self.create_rule(plan_id=0)

    # Threshold validation

    def test_threshold_requires_limit(self):
        with self.assertRaises(ValidationError):
            self.create_rule(
                low_limit=None,
                high_limit=None,
            )

    def test_reversed_threshold_limits(self):
        with self.assertRaises(ValidationError):
            self.create_rule(
                low_limit=150,
                high_limit=100,
            )

    def test_equal_threshold_limits(self):
        with self.assertRaises(ValidationError):
            self.create_rule(
                low_limit=100,
                high_limit=100,
            )

    def test_threshold_rejects_evaluation_window(self):
        with self.assertRaises(ValidationError):
            self.create_rule(
                evaluation_window="PT6H"
            )

    # Measurement context validation

    def test_incomplete_context_pair(self):
        for changes in (
            {"context_type": "ACTIVITY_STATE"},
            {"context_value": "RESTING"},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    self.create_rule(**changes)

    # Non-threshold rule validation

    def test_non_threshold_requires_parameters(self):
        for rule_type in (
            "TREND_CONSECUTIVE",
            "BASELINE_DEVIATION",
            "PERSISTENCE",
        ):
            with self.subTest(rule_type=rule_type):
                with self.assertRaises(ValidationError):
                    self.create_rule(
                        rule_type=rule_type,
                        rule_parameters=None,
                        evaluation_window="PT24H",
                    )

    def test_invalid_reading_counts(self):
        for count in (0, -1, 1.5, True, 2147483648):
            with self.subTest(count=count):
                with self.assertRaises(ValidationError):
                    self.create_rule(
                        rule_type="TREND_CONSECUTIVE",
                        rule_parameters={
                            "direction": "ABOVE",
                            "threshold": 110,
                            "count": count,
                        },
                        evaluation_window="PT24H",
                    )

    def test_invalid_rule_direction(self):
        with self.assertRaises(ValidationError):
            self.create_rule(
                rule_type="TREND_CONSECUTIVE",
                rule_parameters={
                    "direction": "SIDEWAYS",
                    "threshold": 110,
                    "count": 3,
                },
            )

    def test_invalid_baseline_deviation(self):
        for deviation in (0, -10, "NaN", "Infinity"):
            with self.subTest(deviation=deviation):
                with self.assertRaises(ValidationError):
                    self.create_rule(
                        rule_type="BASELINE_DEVIATION",
                        rule_parameters={
                            "direction": "ABOVE",
                            "deviation_percent": deviation,
                        },
                        evaluation_window="P7D",
                    )

    def test_required_evaluation_windows(self):
        configurations = {
            "BASELINE_DEVIATION": {
                "deviation_percent": 30,
            },
            "PERSISTENCE": {
                "threshold": 110,
                "count": 3,
            },
        }

        for rule_type, parameters in configurations.items():
            with self.subTest(rule_type=rule_type):
                with self.assertRaises(ValidationError):
                    self.create_rule(
                        rule_type=rule_type,
                        rule_parameters=parameters,
                        evaluation_window=None,
                    )

    def test_invalid_escalation_delay(self):
        with self.assertRaises(ValidationError):
            self.create_rule(
                escalation_delay_minutes=0
            )

    def test_invalid_severity(self):
        with self.assertRaises(ValidationError):
            self.create_rule(severity="UNKNOWN")

    # Update schema validation

    def test_valid_partial_update(self):
        update = AlertRuleUpdate(
            severity="CRITICAL",
            enabled=False,
        )

        self.assertEqual(
            update.model_dump(exclude_unset=True),
            {
                "severity": "CRITICAL",
                "enabled": False,
            },
        )

    def test_empty_update_rejected(self):
        with self.assertRaises(ValidationError):
            AlertRuleUpdate()

    def test_immutable_fields_rejected(self):
        immutable_fields = {
            "rule_id": 1,
            "plan_id": 2,
            "vital_type_id": 3,
            "rule_type": "THRESHOLD",
            "measured_component": "SYSTOLIC",
        }

        for field, value in immutable_fields.items():
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    AlertRuleUpdate(**{field: value})

    def test_required_update_fields_reject_null(self):
        for field in ("severity", "enabled"):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    AlertRuleUpdate(**{field: None})

    def test_nullable_context_fields(self):
        update = AlertRuleUpdate(
            context_type=None,
            context_value=None,
        )

        self.assertEqual(
            update.model_dump(exclude_unset=True),
            {
                "context_type": None,
                "context_value": None,
            },
        )

if __name__ == '__main__':
    unittest.main()
