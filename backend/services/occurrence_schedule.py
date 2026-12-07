"""Calculate scheduled reading times within monitoring plan boundaries."""

from datetime import datetime, time, timedelta, timezone


def iter_due_times(schedule, window_start, window_end):
    """Yield UTC due times within a half-open generation window."""

    plan_start = datetime.combine(
        schedule["plan_start_date"],
        time.min,
        tzinfo=timezone.utc,
    )

    effective_from = schedule.get("effective_from", plan_start)
    start = max(window_start, plan_start, effective_from)
    end = window_end

    if schedule["plan_end_date"] is not None:
        plan_end = datetime.combine(
            schedule["plan_end_date"] + timedelta(days=1),
            time.min,
            tzinfo=timezone.utc,
        )
        end = min(end, plan_end)

    if start >= end:
        return

    frequency = schedule["frequency_type"]

    if frequency == "INTERVAL":
        minutes = schedule["interval_minutes"]

        if minutes is None or minutes <= 0:
            raise ValueError("Interval must be positive")

        interval = timedelta(minutes=minutes)

        # Keep the interval anchor stable across worker executions.
        elapsed = start - plan_start
        intervals = elapsed // interval

        due_at = plan_start + intervals * interval

        if due_at < start:
            due_at += interval

        while due_at < end:
            yield due_at
            due_at += interval

        return

    if frequency not in ("DAILY", "SPECIFIC_DAYS"):
        raise ValueError("Unsupported schedule frequency")

    current_date = start.astimezone(timezone.utc).date()

    while True:
        due_at = datetime.combine(
            current_date,
            schedule["scheduled_time"],
            tzinfo=timezone.utc,
        )

        if due_at >= end:
            break

        eligible_day = (
            frequency == "DAILY"
            or current_date.isoweekday() in schedule["days_of_week"]
        )

        if due_at >= start and eligible_day:
            yield due_at

        current_date += timedelta(days=1)


def iter_occurrence_slots(schedule, window_start, window_end):
    """Yield scheduled slots and their grace deadlines."""

    grace = timedelta(minutes=schedule["grace_period_minutes"])

    for due_at in iter_due_times(
        schedule, window_start, window_end
    ):
        yield {
            "schedule_id": schedule["schedule_id"],
            "due_at": due_at,
            "grace_deadline_at": due_at + grace,
        }
