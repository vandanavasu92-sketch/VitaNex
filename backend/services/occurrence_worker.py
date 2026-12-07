from datetime import timedelta

from backend.services.occurrence_schedule import iter_occurrence_slots
from backend.services.worker_db import worker_connection


def generate_scheduled_occurrences(horizon_days=7):
    """Generate scheduled occurrences for active monitoring schedules."""

    if not 1 <= horizon_days <= 30:
        raise ValueError("Generation horizon must be between 1 and 30 days")

    created = 0

    with worker_connection() as (_, cur):
        # Synchronize generation with monitoring plan and schedule changes.
        cur.execute("SELECT pg_advisory_xact_lock(72631, 2)")

        cur.execute("SELECT clock_timestamp() AS evaluated_at")
        now = cur.fetchone()["evaluated_at"]

        window_end = now + timedelta(days=horizon_days)

        cur.execute(
            """
            SELECT
                s.schedule_id,
                s.frequency_type,
                s.scheduled_time,
                s.days_of_week,
                s.interval_minutes,
                s.grace_period_minutes,
                s.escalation_delay_minutes,
                s.expected_source,
                s.device_id,
                s.effective_from,
                p.start_date AS plan_start_date,
                p.end_date AS plan_end_date
            FROM public.monitoring_schedule s
            JOIN public.monitoring_plan p
                ON p.plan_id = s.plan_id
            WHERE s.schedule_status = 'ACTIVE'
              AND p.status = 'ACTIVE'
              AND p.start_date <= %s
              AND (
                  p.end_date IS NULL
                  OR p.end_date >=
                     (s.effective_from AT TIME ZONE 'UTC')::date
              )
            ORDER BY s.schedule_id
            """,
            (window_end.date(),),
        )

        schedules = cur.fetchall()

        for schedule in schedules:
            for slot in iter_occurrence_slots(
                schedule,
                schedule["effective_from"],
                window_end,
            ):
                cur.execute(
                    """
                    INSERT INTO public.scheduled_reading_occurrence (
                        schedule_id,
                        due_at,
                        grace_deadline_at,
                        status,
                        expected_source,
                        expected_device_id,
                        escalation_delay_minutes
                    )
                    VALUES (
                        %s, %s, %s, 'PENDING', %s, %s, %s
                    )
                    ON CONFLICT (schedule_id, due_at)
                    WHERE status <> 'CANCELLED'
                    DO NOTHING
                    """,
                    (
                        slot["schedule_id"],
                        slot["due_at"],
                        slot["grace_deadline_at"],
                        schedule["expected_source"],
                        schedule["device_id"],
                        schedule["escalation_delay_minutes"],
                    ),
                )

                created += cur.rowcount

    return created


def evaluate_scheduled_occurrences():
    """Match eligible readings and mark overdue occurrences as missed."""
    completed = 0
    reconciled = 0

    with worker_connection() as (_, cur):
        cur.execute("SELECT pg_advisory_xact_lock(72631, 2)")
        cur.execute("SELECT clock_timestamp() AS evaluated_at")
        now = cur.fetchone()["evaluated_at"]

        # Identify due occurrences with at least one eligible reading.
        cur.execute(
            """
            SELECT
                o.occurrence_id,
                o.status,
                o.due_at,
                o.grace_deadline_at,
                p.patient_id,
                s.vital_type_id,
                COALESCE(
                    o.expected_source,
                    s.expected_source
                ) AS expected_source,
                CASE
                    WHEN o.expected_source IS NULL
                        THEN s.device_id
                    ELSE o.expected_device_id
                END AS expected_device_id
            FROM public.scheduled_reading_occurrence o
            JOIN public.monitoring_schedule s
                ON s.schedule_id = o.schedule_id
            JOIN public.monitoring_plan p
                ON p.plan_id = s.plan_id
            WHERE o.status IN ('PENDING', 'MISSED')
              AND o.due_at <= %s
              AND EXISTS (
                  SELECT 1
                  FROM public.vital_reading r
                  WHERE r.patient_id = p.patient_id
                    AND r.vital_type_id = s.vital_type_id
                    AND r.quality_status = 'VALID'
                    AND r.recorded_at BETWEEN
                        o.due_at AND o.grace_deadline_at
                    AND r.received_at <= %s
                    AND r.source = COALESCE(
                        o.expected_source,
                        s.expected_source
                    )
                    AND r.device_id IS NOT DISTINCT FROM (
                        CASE
                            WHEN o.expected_source IS NULL
                                THEN s.device_id
                            ELSE o.expected_device_id
                        END
                    )
                    AND NOT EXISTS (
                        SELECT 1
                        FROM public.scheduled_reading_occurrence m
                        WHERE m.matched_reading_id = r.reading_id
                    )
              )
            ORDER BY o.due_at, o.occurrence_id
            """,
            (now, now),
        )

        occurrences = cur.fetchall()

        for occurrence in occurrences:
            # Recheck availability after each successful match.
            cur.execute(
                """
                SELECT r.reading_id
                FROM public.vital_reading r
                WHERE r.patient_id = %s
                  AND r.vital_type_id = %s
                  AND r.quality_status = 'VALID'
                  AND r.recorded_at BETWEEN %s AND %s
                  AND r.received_at <= %s
                  AND r.source = %s
                  AND r.device_id IS NOT DISTINCT FROM %s
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.scheduled_reading_occurrence m
                      WHERE m.matched_reading_id = r.reading_id
                  )
                ORDER BY r.recorded_at, r.reading_id
                LIMIT 1
                """,
                (
                    occurrence["patient_id"],
                    occurrence["vital_type_id"],
                    occurrence["due_at"],
                    occurrence["grace_deadline_at"],
                    now,
                    occurrence["expected_source"],
                    occurrence["expected_device_id"],
                ),
            )

            reading = cur.fetchone()

            if reading is None:
                continue

            cur.execute(
                """
                UPDATE public.scheduled_reading_occurrence
                SET status = 'COMPLETED',
                    matched_reading_id = %s,
                    completed_at = %s,
                    last_evaluated_at = %s
                WHERE occurrence_id = %s
                  AND status IN ('PENDING', 'MISSED')
                """,
                (
                    reading["reading_id"],
                    now,
                    now,
                    occurrence["occurrence_id"],
                ),
            )

            if cur.rowcount:
                completed += 1

                if occurrence["status"] == "MISSED":
                    reconciled += 1

        # Mark unmatched occurrences after their grace period expires.
        cur.execute(
            """
            UPDATE public.scheduled_reading_occurrence
            SET status = 'MISSED',
                missed_at = %s,
                last_evaluated_at = %s
            WHERE status = 'PENDING'
              AND grace_deadline_at < %s
            """,
            (now, now, now),
        )

        missed = cur.rowcount

    return {
        "completed": completed,
        "reconciled": reconciled,
        "missed": missed,
    }
