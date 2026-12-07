import unittest
from datetime import date, time

from pydantic import ValidationError

from backend.schemas.monitoring import (
    MonitoringPlanCreate,
    MonitoringPlanUpdate,
    MonitoringScheduleCreate,
    MonitoringScheduleUpdate,
)


class MonitoringPlanCreateTests(unittest.TestCase):

    def setUp(self):
        self.payload = {
            "plan_name": "Cardiac monitoring",
            "start_date": "2026-12-07",
            "end_date": "2027-01-07",
        }

    def test_valid_plan(self):
        plan = MonitoringPlanCreate(**self.payload)
        self.assertEqual(plan.plan_name, "Cardiac monitoring")
        self.assertEqual(plan.start_date, date(2026, 12, 7))
        self.assertEqual(plan.end_date, date(2027, 1, 7))

    def test_optional_end_date(self):
        payload = self.payload.copy()
        del payload["end_date"]
        plan = MonitoringPlanCreate(**payload)
        self.assertIsNone(plan.end_date)

    def test_name_whitespace_normalization(self):
        plan = MonitoringPlanCreate(
            **{
                **self.payload,
                "plan_name": "  Cardiac monitoring  ",
            }
        )
        self.assertEqual(plan.plan_name, "Cardiac monitoring")

    def test_invalid_plan_names(self):
        for name in ("", "   ", "A" * 121, None):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    MonitoringPlanCreate(
                        **{**self.payload, "plan_name": name}
                    )

    def test_invalid_date_range(self):
        with self.assertRaises(ValidationError):
            MonitoringPlanCreate(
                **{
                    **self.payload,
                    "end_date": "2026-12-06",
                }
            )

    def test_missing_start_date(self):
        with self.assertRaises(ValidationError):
            MonitoringPlanCreate(
                plan_name="Cardiac monitoring"
            )

    def test_unexpected_fields(self):
        for field in (
            "patient_id",
            "clinician_id",
            "plan_id",
            "status",
            "created_at",
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    MonitoringPlanCreate(
                        **{**self.payload, field: 1}
                    )


class MonitoringPlanUpdateTests(unittest.TestCase):

    def test_valid_partial_updates(self):
        for payload in (
            {"plan_name": "Updated plan"},
            {"start_date": "2026-12-08"},
            {"end_date": "2027-02-07"},
            {"status": "ACTIVE"},
            {"status": "COMPLETED"},
            {"status": "CANCELLED"},
        ):
            with self.subTest(payload=payload):
                update = MonitoringPlanUpdate(**payload)
                self.assertEqual(
                    update.model_fields_set,
                    set(payload),
                )

    def test_explicit_end_date_removal(self):
        update = MonitoringPlanUpdate(end_date=None)

        self.assertEqual(
            update.model_dump(exclude_unset=True),
            {"end_date": None},
        )

    def test_omitted_fields_preserved(self):
        update = MonitoringPlanUpdate(
            plan_name="Updated plan"
        )

        self.assertEqual(
            update.model_dump(exclude_unset=True),
            {"plan_name": "Updated plan"},
        )

    def test_empty_update_rejected(self):
        with self.assertRaises(ValidationError):
            MonitoringPlanUpdate()

    def test_invalid_status(self):
        with self.assertRaises(ValidationError):
            MonitoringPlanUpdate(status="INVALID")

    def test_invalid_date_range(self):
        with self.assertRaises(ValidationError):
            MonitoringPlanUpdate(
                start_date="2027-02-01",
                end_date="2027-01-01",
            )

    def test_explicit_null_rejected(self):
        for field in ("plan_name", "start_date", "status"):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    MonitoringPlanUpdate(**{field: None})

    def test_immutable_fields_rejected(self):
        for field in (
            "patient_id",
            "clinician_id",
            "plan_id",
            "created_at",
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    MonitoringPlanUpdate(**{field: 1})

    def test_invalid_plan_names(self):
        for name in ("", "   ", "A" * 121):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    MonitoringPlanUpdate(plan_name=name)




class MonitoringScheduleCreateTests(unittest.TestCase):

    def setUp(self):
        self.payload = {
            "vital_type_id": 3,
            "frequency_type": "DAILY",
            "scheduled_time": "09:00",
            "expected_source": "MANUAL",
        }

    def test_valid_daily_schedule(self):
        schedule = MonitoringScheduleCreate(**self.payload)

        self.assertEqual(schedule.scheduled_time, time(9, 0))
        self.assertEqual(schedule.grace_period_minutes, 30)
        self.assertIsNone(schedule.device_id)

    def test_valid_specific_days_schedule(self):
        schedule = MonitoringScheduleCreate(**{
            **self.payload,
            "frequency_type": "SPECIFIC_DAYS",
            "days_of_week": [1, 3, 5],
        })

        self.assertEqual(schedule.days_of_week, [1, 3, 5])

    def test_valid_interval_schedule(self):
        schedule = MonitoringScheduleCreate(**{
            **self.payload,
            "frequency_type": "INTERVAL",
            "scheduled_time": None,
            "interval_minutes": 60,
        })

        self.assertEqual(schedule.interval_minutes, 60)
        self.assertIsNone(schedule.scheduled_time)

    def test_valid_device_schedule(self):
        schedule = MonitoringScheduleCreate(**{
            **self.payload,
            "expected_source": "DEVICE",
            "device_id": 1,
        })

        self.assertEqual(schedule.device_id, 1)

    def test_invalid_daily_configuration(self):
        for changes in (
            {"scheduled_time": None},
            {"interval_minutes": 60},
            {"days_of_week": [1, 3]},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleCreate(**{
                        **self.payload, **changes
                    })

    def test_invalid_specific_days_configuration(self):
        for days in (None, [], [0], [8], [1, 1]):
            with self.subTest(days=days):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleCreate(**{
                        **self.payload,
                        "frequency_type": "SPECIFIC_DAYS",
                        "days_of_week": days,
                    })

    def test_invalid_interval_configuration(self):
        for changes in (
            {"interval_minutes": None},
            {"interval_minutes": 0},
            {"interval_minutes": -1},
            {
                "interval_minutes": 60,
                "scheduled_time": "09:00",
            },
            {
                "interval_minutes": 60,
                "days_of_week": [1, 3],
            },
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleCreate(**{
                        **self.payload,
                        "frequency_type": "INTERVAL",
                        "scheduled_time": None,
                        **changes,
                    })

    def test_invalid_source_device_association(self):
        for changes in (
            {"expected_source": "DEVICE"},
            {"device_id": 1},
            {"expected_source": "INVALID"},
            {
                "expected_source": "DEVICE",
                "device_id": 0,
            },
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleCreate(**{
                        **self.payload, **changes
                    })

    def test_invalid_numeric_constraints(self):
        for changes in (
            {"vital_type_id": 0},
            {"vital_type_id": 10},
            {"grace_period_minutes": -1},
            {"escalation_delay_minutes": 0},
            {"escalation_delay_minutes": -1},
            {"grace_period_minutes": 2147483648},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleCreate(**{
                        **self.payload, **changes
                    })

    def test_timezone_aware_time_rejected(self):
        with self.assertRaises(ValidationError):
            MonitoringScheduleCreate(**{
                **self.payload,
                "scheduled_time": "09:00:00+02:00",
            })

    def test_unexpected_fields_rejected(self):
        for field in (
            "schedule_id",
            "plan_id",
            "patient_id",
            "clinician_id",
            "schedule_status",
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleCreate(**{
                        **self.payload, field: 1
                    })


class MonitoringScheduleUpdateTests(unittest.TestCase):

    def test_valid_partial_updates(self):
        for payload in (
            {"scheduled_time": "10:00"},
            {"grace_period_minutes": 45},
            {"interval_minutes": 90},
            {"days_of_week": [2, 4, 6]},
            {"expected_source": "DEVICE", "device_id": 1},
        ):
            with self.subTest(payload=payload):
                update = MonitoringScheduleUpdate(**payload)

                self.assertEqual(
                    update.model_fields_set,
                    set(payload),
                )

    def test_valid_status_values(self):
        for status in ("ACTIVE", "PAUSED", "ENDED"):
            with self.subTest(status=status):
                update = MonitoringScheduleUpdate(
                    schedule_status=status
                )

                self.assertEqual(update.schedule_status, status)

    def test_explicit_optional_field_removal(self):
        for field in (
            "scheduled_time",
            "days_of_week",
            "interval_minutes",
            "escalation_delay_minutes",
            "device_id",
        ):
            with self.subTest(field=field):
                update = MonitoringScheduleUpdate(
                    **{field: None}
                )

                self.assertEqual(
                    update.model_dump(exclude_unset=True),
                    {field: None},
                )

    def test_omitted_fields_preserved(self):
        update = MonitoringScheduleUpdate(
            grace_period_minutes=45
        )

        self.assertEqual(
            update.model_dump(exclude_unset=True),
            {"grace_period_minutes": 45},
        )

    def test_empty_update_rejected(self):
        with self.assertRaises(ValidationError):
            MonitoringScheduleUpdate()

    def test_invalid_status_rejected(self):
        with self.assertRaises(ValidationError):
            MonitoringScheduleUpdate(
                schedule_status="CANCELLED"
            )

    def test_required_fields_cannot_be_null(self):
        for field in (
            "frequency_type",
            "grace_period_minutes",
            "expected_source",
            "schedule_status",
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleUpdate(
                        **{field: None}
                    )

    def test_immutable_fields_rejected(self):
        for field in (
            "schedule_id",
            "plan_id",
            "vital_type_id",
            "patient_id",
            "clinician_id",
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleUpdate(
                        **{field: 1}
                    )

    def test_invalid_numeric_updates(self):
        for payload in (
            {"interval_minutes": 0},
            {"grace_period_minutes": -1},
            {"escalation_delay_minutes": 0},
            {"device_id": 0},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(ValidationError):
                    MonitoringScheduleUpdate(**payload)


if __name__ == "__main__":
    unittest.main()
