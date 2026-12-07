import unittest
from datetime import date, datetime, time, timedelta, timezone

from backend.services.occurrence_schedule import (
    iter_due_times,
    iter_occurrence_slots,
)


def utc(day, hour=0, minute=0):
    return datetime(
        2026, 12, day, hour, minute, tzinfo=timezone.utc
    )


class OccurrenceScheduleTests(unittest.TestCase):

    def setUp(self):
        self.schedule = {
            "schedule_id": 1,
            "plan_start_date": date(2026, 12, 7),
            "plan_end_date": date(2026, 12, 10),
            "frequency_type": "DAILY",
            "scheduled_time": time(9, 0),
            "days_of_week": None,
            "interval_minutes": None,
            "grace_period_minutes": 30,
        }

    def due_times(self, start, end):
        return list(iter_due_times(self.schedule, start, end))

    def test_daily_schedule(self):
        self.assertEqual(
            self.due_times(utc(7), utc(10)),
            [utc(7, 9), utc(8, 9), utc(9, 9)],
        )

    def test_specific_weekdays(self):
        self.schedule.update(
            frequency_type="SPECIFIC_DAYS",
            days_of_week=[1, 3, 5],
        )
        self.assertEqual(
            self.due_times(utc(7), utc(11)),
            [utc(7, 9), utc(9, 9)],
        )

    def test_interval_schedule(self):
        self.schedule.update(
            frequency_type="INTERVAL",
            interval_minutes=90,
        )
        self.assertEqual(
            self.due_times(utc(7), utc(7, 6)),
            [utc(7), utc(7, 1, 30),
             utc(7, 3), utc(7, 4, 30)],
        )

    def test_interval_anchor_remains_stable(self):
        self.schedule.update(
            frequency_type="INTERVAL",
            interval_minutes=100,
        )

        complete = self.due_times(utc(7), utc(10))

        split = (
            self.due_times(utc(7), utc(8))
            + self.due_times(utc(8), utc(10))
        )

        self.assertEqual(complete, split)
        self.assertEqual(
            self.due_times(utc(8), utc(8, 3)),
            [utc(8, 1), utc(8, 2, 40)],
        )

    def test_plan_start_boundary(self):
        self.assertEqual(
            self.due_times(utc(5), utc(8)),
            [utc(7, 9)],
        )

    def test_inclusive_plan_end_date(self):
        self.assertEqual(
            self.due_times(utc(10), utc(13)),
            [utc(10, 9)],
        )

    def test_open_ended_plan(self):
        self.schedule["plan_end_date"] = None
        self.assertEqual(
            self.due_times(utc(11), utc(13)),
            [utc(11, 9), utc(12, 9)],
        )

    def test_window_start_is_inclusive(self):
        self.assertEqual(
            self.due_times(utc(7, 9), utc(8)),
            [utc(7, 9)],
        )

    def test_window_end_is_exclusive(self):
        self.assertEqual(
            self.due_times(utc(7), utc(7, 9)),
            [],
        )

    def test_past_due_time_excluded_from_window(self):
        self.assertEqual(
            self.due_times(utc(7, 10), utc(8)),
            [],
        )

    def test_empty_window(self):
        self.assertEqual(
            self.due_times(utc(7), utc(7)),
            [],
        )

    def test_window_outside_plan(self):
        self.assertEqual(
            self.due_times(utc(11), utc(13)),
            [],
        )

    def test_grace_deadline(self):
        slots = list(iter_occurrence_slots(
            self.schedule, utc(7), utc(8)
        ))

        self.assertEqual(len(slots), 1)
        self.assertEqual(slots[0]["schedule_id"], 1)
        self.assertEqual(slots[0]["due_at"], utc(7, 9))
        self.assertEqual(
            slots[0]["grace_deadline_at"], utc(7, 9, 30)
        )

    def test_zero_grace_period(self):
        self.schedule["grace_period_minutes"] = 0
        slots = list(iter_occurrence_slots(
            self.schedule, utc(7), utc(8)
        ))

        self.assertEqual(
            slots[0]["due_at"],
            slots[0]["grace_deadline_at"],
        )

    def test_grace_period_crosses_midnight(self):
        self.schedule["scheduled_time"] = time(23, 45)

        slots = list(iter_occurrence_slots(
            self.schedule, utc(7), utc(8)
        ))

        self.assertEqual(
            slots[0]["grace_deadline_at"], utc(8, 0, 15)
        )

    def test_invalid_interval(self):
        self.schedule["frequency_type"] = "INTERVAL"

        for minutes in (None, 0, -10):
            with self.subTest(minutes=minutes):
                self.schedule["interval_minutes"] = minutes
                with self.assertRaises(ValueError):
                    self.due_times(utc(7), utc(8))

    def test_unsupported_frequency(self):
        self.schedule["frequency_type"] = "UNKNOWN"

        with self.assertRaises(ValueError):
            self.due_times(utc(7), utc(8))



    def test_effective_timestamp_excludes_earlier_days(self):
        self.schedule["effective_from"] = utc(8, 10)

        self.assertEqual(
            self.due_times(utc(7), utc(11)),
            [utc(9, 9), utc(10, 9)],
        )

    def test_effective_timestamp_before_daily_slot(self):
        self.schedule["effective_from"] = utc(8, 8)

        self.assertEqual(
            self.due_times(utc(7), utc(9)),
            [utc(8, 9)],
        )

    def test_effective_timestamp_at_due_time(self):
        self.schedule["effective_from"] = utc(8, 9)

        self.assertEqual(
            self.due_times(utc(7), utc(9)),
            [utc(8, 9)],
        )

    def test_effective_timestamp_preserves_interval_anchor(self):
        self.schedule.update(
            frequency_type="INTERVAL",
            interval_minutes=90,
            effective_from=utc(7, 2),
        )

        self.assertEqual(
            self.due_times(utc(7), utc(7, 6)),
            [utc(7, 3), utc(7, 4, 30)],
        )

    def test_effective_timestamp_specific_weekdays(self):
        self.schedule.update(
            frequency_type="SPECIFIC_DAYS",
            days_of_week=[1, 3, 5],
            effective_from=utc(7, 10),
        )

        self.assertEqual(
            self.due_times(utc(7), utc(11)),
            [utc(9, 9)],
        )

    def test_effective_timestamp_after_window(self):
        self.schedule["effective_from"] = utc(10)

        self.assertEqual(
            self.due_times(utc(7), utc(9)),
            [],
        )

    def test_effective_timestamp_before_plan_start(self):
        self.schedule["effective_from"] = utc(5)

        self.assertEqual(
            self.due_times(utc(5), utc(8)),
            [utc(7, 9)],
        )


if __name__ == "__main__":
    unittest.main()
