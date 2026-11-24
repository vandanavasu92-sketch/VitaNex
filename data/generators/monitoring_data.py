
import random
from datetime import date, datetime, time, timedelta, timezone

COMPATIBLE_DEVICES = {
    1: {"BP_MONITOR"},
    2: {"SMARTWATCH"},
    3: {"PULSE_OXIMETER", "SMARTWATCH"},
    4: {"GLUCOSE_METER", "CGM"},
    5: {"THERMOMETER"},
    6: {"SMART_SCALE"},
    7: {"RESPIRATORY_MONITOR"},
    8: {"FITNESS_TRACKER", "SMARTWATCH"},
    9: {"SLEEP_TRACKER", "SMARTWATCH"},
}


def generate_monitoring_plans(patients, seed=42):
    """
    Generate one synthetic monitoring plan for each patient.

    patients: iterable of dictionaries containing
              patient_id and clinician_id.
    """
    rng = random.Random(seed)
    plans = []

    for patient in patients:

        # Ensure every monitoring plan covers the
        # September 1–16, 2026 observation window.
        duration_days = rng.choice([90, 180, 365])

        latest_start = date(2026, 9, 1)
        earliest_start = date(2026, 9, 16) - timedelta(
            days=duration_days
        )

        start_date = earliest_start + timedelta(
            days=rng.randint(
                0, (latest_start - earliest_start).days
            )
        )

        end_date = start_date + timedelta(days=duration_days)

        plans.append({
            "patient_id": patient["patient_id"],
            "clinician_id": patient["clinician_id"],
            "plan_name": rng.choice([
                "General Health Monitoring",
                "Cardiovascular Monitoring",
                "Metabolic Health Monitoring",
                "Preventive Wellness Monitoring",
            ]),
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "status": "COMPLETED" if end_date < date(2026, 11, 7)
                      else "ACTIVE",
        })

    return plans



def generate_monitoring_schedules(plans, devices, seed=42):
    """
    Generate sample monitoring schedules for existing plans.

    plans: dictionaries with plan_id and patient_id.
    devices: dictionaries with device_id and patient_id.
    """
    rng = random.Random(seed)
    device_rng = random.Random(seed + 1)
    schedules = []


    # Index devices by patient and device type for fast lookup.
    devices_by_patient = {}

    for device in devices:
        patient_devices = devices_by_patient.setdefault(
            device["patient_id"], {}
        )
        patient_devices.setdefault(
            device["device_type"], []
        ).append(device["device_id"])

    for plan_index, plan in enumerate(plans):
        patient_id = plan["patient_id"]

        # For 3,000 plans: 2,450 receive 8 schedules,
        # and 550 receive 7 schedules.
        schedules_per_plan = 8 if plan_index < 2450 else 7

        # Randomly select distinct vital types for this plan.
        selected_vital_types = rng.sample(
            range(1, 10),
            schedules_per_plan
        )

        for vital_type_id in selected_vital_types:

            if vital_type_id == 2:
                frequency_type = "INTERVAL"
                scheduled_time = None
                days_of_week = None
                interval_minutes = 60

            elif vital_type_id in (6, 9):
                frequency_type = "SPECIFIC_DAYS"
                scheduled_time = "08:00:00"
                days_of_week = [1, 5]
                interval_minutes = None

            else:
                frequency_type = "DAILY"
                scheduled_time = "08:00:00"
                days_of_week = None
                interval_minutes = None

            # Find devices compatible with this vital type.
            patient_devices = devices_by_patient.get(patient_id, {})

            compatible_device_ids = [
                device_id
                for device_type in COMPATIBLE_DEVICES[vital_type_id]
                for device_id in patient_devices.get(device_type, [])
            ]


            # Use manual entry when no compatible device is available.
            if compatible_device_ids:
                expected_source = device_rng.choice(["DEVICE", "MANUAL"])
            else:
                expected_source = "MANUAL"

            device_id = (
                device_rng.choice(compatible_device_ids)
                if expected_source == "DEVICE"
                else None
            )


            schedules.append({
                "plan_id": plan["plan_id"],
                "vital_type_id": vital_type_id,
                "frequency_type": frequency_type,
                "scheduled_time": scheduled_time,
                "days_of_week": days_of_week,
                "interval_minutes": interval_minutes,
                "grace_period_minutes": 30,
                "escalation_delay_minutes": 60,
                "expected_source": expected_source,
                "device_id": device_id,
                "schedule_status": "ACTIVE",
            })

    return schedules


def generate_scheduled_occurrences(
    schedules,
    start_date,
    end_date,
):
    """
    Generate pending occurrences for DAILY and
    SPECIFIC_DAYS monitoring schedules.

    Dates are inclusive. Times are interpreted as UTC
    for this initial test implementation.
    """

    occurrences = []

    for schedule in schedules:
        # Restrict occurrence generation to the monitoring
        # plan's active date range.
        plan_start = date.fromisoformat(schedule["plan_start_date"])

        plan_end = (
            date.fromisoformat(schedule["plan_end_date"])
            if schedule.get("plan_end_date")
            else end_date
        )

        effective_start = max(start_date, plan_start)
        effective_end = min(end_date, plan_end)

        # No occurrences if the plan is outside the requested range.
        if effective_start > effective_end:
            continue

        if schedule["frequency_type"] == "INTERVAL":
            interval_minutes = schedule["interval_minutes"]

            if interval_minutes is None or interval_minutes <= 0:
                raise ValueError("INTERVAL schedules require a positive interval")

            current_time = datetime.combine(
                effective_start,
                time.min,
                tzinfo=timezone.utc,
            )

            end_time = datetime.combine(
                effective_end + timedelta(days=1),
                time.min,
                tzinfo=timezone.utc,
            )

            while current_time < end_time:
                grace_deadline = current_time + timedelta(
                    minutes=schedule["grace_period_minutes"]
                )

                occurrences.append({
                    "schedule_id": schedule["schedule_id"],
                    "due_at": current_time.isoformat(),
                    "grace_deadline_at": grace_deadline.isoformat(),
                    "status": "PENDING",
                    "matched_reading_id": None,
                    "completed_at": None,
                    "missed_at": None,
                    "last_evaluated_at": None,
                })

                current_time += timedelta(minutes=interval_minutes)

            continue

        current_date = effective_start


        while current_date <= effective_end:
            if schedule["frequency_type"] == "SPECIFIC_DAYS":
                if current_date.isoweekday() not in schedule["days_of_week"]:
                    current_date += timedelta(days=1)
                    continue

            scheduled_time = time.fromisoformat(
                schedule["scheduled_time"]
            )

            due_at = datetime.combine(
                current_date,
                scheduled_time,
                tzinfo=timezone.utc,
            )

            grace_deadline = due_at + timedelta(
                minutes=schedule["grace_period_minutes"]
            )

            occurrences.append({
                "schedule_id": schedule["schedule_id"],
                "due_at": due_at.isoformat(),
                "grace_deadline_at": grace_deadline.isoformat(),
                "status": "PENDING",
                "matched_reading_id": None,
                "completed_at": None,
                "missed_at": None,
                "last_evaluated_at": None,
            })

            current_date += timedelta(days=1)

    return occurrences


def count_scheduled_occurrences(schedules, start_date, end_date):
    """
    Count scheduled occurrences without retaining them in memory.
    Uses the same scheduling logic as the generator.
    """
    total = 0

    for schedule in schedules:
        plan_start = date.fromisoformat(schedule["plan_start_date"])
        plan_end = (
            date.fromisoformat(schedule["plan_end_date"])
            if schedule.get("plan_end_date")
            else end_date
        )

        effective_start = max(start_date, plan_start)
        effective_end = min(end_date, plan_end)

        if effective_start > effective_end:
            continue

        if schedule["frequency_type"] == "INTERVAL":
            interval = schedule["interval_minutes"]
            if interval is None or interval <= 0:
                raise ValueError("Invalid interval")

            total_minutes = (
                effective_end - effective_start
            ).days * 1440 + 1440

            total += (
                total_minutes + interval - 1
            ) // interval

        elif schedule["frequency_type"] == "DAILY":
            total += (effective_end - effective_start).days + 1

        elif schedule["frequency_type"] == "SPECIFIC_DAYS":
            current = effective_start

            while current <= effective_end:
                if current.isoweekday() in schedule["days_of_week"]:
                    total += 1
                current += timedelta(days=1)

    return total



def select_extended_observation_plans(
    schedules,
    extra_day,
    allocation=None,
):
    """
    Select plans that receive an additional observation day.

    The allocation specifies how many plans to select
    for each additional-occurrence contribution.
    """
    from collections import defaultdict

    if allocation is None:
        allocation = {5: 12, 29: 1675}

    contributions = defaultdict(int)

    for schedule in schedules:
        count = count_scheduled_occurrences(
            [schedule],
            extra_day,
            extra_day,
        )
        contributions[schedule["plan_id"]] += count

    selected = set()

    for contribution, required_plans in sorted(allocation.items()):
        eligible = sorted(
            plan_id
            for plan_id, count in contributions.items()
            if count == contribution
        )

        if len(eligible) < required_plans:
            raise ValueError(
                f"Not enough plans contributing {contribution} occurrences"
            )

        selected.update(eligible[:required_plans])

    return selected


def iter_scheduled_occurrences(
    schedules,
    start_date,
    extended_plan_ids,
):
    """
    Yield occurrences one at a time.

    Selected plans receive 16 observation days;
    other plans receive 15 days.
    """
    for schedule in schedules:
        observation_days = (
            16 if schedule["plan_id"] in extended_plan_ids
            else 15
        )

        observation_end = start_date + timedelta(
            days=observation_days - 1
        )

        for occurrence in generate_scheduled_occurrences(
            [schedule],
            start_date,
            observation_end,
        ):
            yield occurrence


# Synthetic measurement configurations for numeric vital types.
# These are demonstration ranges, not clinical alert thresholds.
VITAL_VALUE_CONFIG = {
    2: {"mean": 75, "std": 12, "min": 40, "max": 150, "unit": None},
    3: {"mean": 97, "std": 2, "min": 85, "max": 100, "unit": None},
    4: {"mean": 110, "std": 25, "min": 60, "max": 250, "unit": "mg/dL"},
    5: {"mean": 36.8, "std": 0.5, "min": 35, "max": 40, "unit": "C"},
    6: {"mean": 75, "std": 15, "min": 35, "max": 180, "unit": "kg"},
    7: {"mean": 16, "std": 3, "min": 8, "max": 35, "unit": None},
}



def generate_numeric_vital_value(vital_type_id, rng):
    """
    Generate a synthetic numeric measurement for vital types 2-7.

    Returns a numeric value rounded to two decimal places.
    """
    if vital_type_id not in VITAL_VALUE_CONFIG:
        raise ValueError(
            f"Unsupported numeric vital type: {vital_type_id}"
        )

    config = VITAL_VALUE_CONFIG[vital_type_id]

    value = rng.gauss(config["mean"], config["std"])

    # Keep simulated values within configured limits.
    value = max(config["min"], min(config["max"], value))

    return round(value, 2)


def build_schedule_patient_lookup(plans, schedules):
    """
    Connect monitoring schedules to their patients
    using the monitoring plan.

    Returns a dictionary indexed by schedule_id.
    """
    plan_patients = {
        plan["plan_id"]: plan["patient_id"]
        for plan in plans
    }

    schedule_patients = {}

    for schedule in schedules:
        plan_id = schedule["plan_id"]

        if plan_id not in plan_patients:
            raise ValueError(
                f"Schedule references unknown plan: {plan_id}"
            )

        schedule_patients[schedule["schedule_id"]] = {
            "patient_id": plan_patients[plan_id],
            "vital_type_id": schedule["vital_type_id"],
            "device_id": schedule["device_id"],
            "source": schedule["expected_source"],
        }

    return schedule_patients


def generate_vital_reading_record(
    schedule_info, recorded_at, rng
):
    """
    Generate one synthetic vital_reading record.

    Blood pressure, steps, and sleep require
    corresponding detail records during loading.
    """
    from datetime import timedelta

    vital_type_id = schedule_info["vital_type_id"]
    source = schedule_info["source"]
    device_id = schedule_info["device_id"]

    if source not in ("DEVICE", "MANUAL"):
        raise ValueError("Invalid reading source")

    if (source == "DEVICE") != (device_id is not None):
        raise ValueError("Inconsistent source and device_id")

    numeric_value = None
    original_unit = None

    if vital_type_id in VITAL_VALUE_CONFIG:
        numeric_value = generate_numeric_vital_value(
            vital_type_id, rng
        )
        original_unit = VITAL_VALUE_CONFIG[
            vital_type_id
        ]["unit"]
    elif vital_type_id not in (1, 8, 9):
        raise ValueError(
            f"Unsupported vital type: {vital_type_id}"
        )

    received_at = recorded_at + timedelta(
        seconds=rng.randint(0, 300)
    )

    return {
        "patient_id": schedule_info["patient_id"],
        "vital_type_id": vital_type_id,
        "device_id": device_id,
        "numeric_value": numeric_value,
        "raw_value": None,
        "original_unit": original_unit,
        "recorded_at": recorded_at.isoformat(),
        "received_at": received_at.isoformat(),
        "source": source,
        "quality_status": "VALID",
        "external_event_id": None,
    }


def calculate_completion_targets(
    occurrence_counts, completion_rate=0.84
):
    """
    Calculate completed and missed occurrence targets
    for each vital type.

    occurrence_counts: {vital_type_id: occurrence_count}
    """
    if not 0 <= completion_rate <= 1:
        raise ValueError("Completion rate must be between 0 and 1")

    targets = {}

    for vital_type_id, total in sorted(occurrence_counts.items()):
        completed = round(total * completion_rate)
        missed = total - completed

        targets[vital_type_id] = {
            "completed": completed,
            "missed": missed,
        }

    return targets



def iter_occurrences_with_status(
    occurrences, schedule_types, completion_targets, seed=42
):
    """
    Assign COMPLETED or MISSED statuses to occurrences.

    schedule_types maps schedule_id to vital_type_id.
    completion_targets contains exact completed/missed counts.
    """
    import random

    rng = random.Random(seed)

    remaining = {
        vital_type_id: dict(counts)
        for vital_type_id, counts in completion_targets.items()
    }

    for occurrence in occurrences:
        schedule_id = occurrence["schedule_id"]
        vital_type_id = schedule_types[schedule_id]

        counts = remaining[vital_type_id]
        available = counts["completed"] + counts["missed"]

        if available <= 0:
            raise ValueError(
                f"Too many occurrences for vital type {vital_type_id}"
            )

        probability = counts["completed"] / available

        if rng.random() < probability:
            status = "COMPLETED"
        else:
            status = "MISSED"

        counts[status.lower()] -= 1

        result = dict(occurrence)
        result["status"] = status

        yield result

    for vital_type_id, counts in remaining.items():
        if counts["completed"] != 0 or counts["missed"] != 0:
            raise ValueError(
                f"Incomplete allocation for vital type {vital_type_id}"
            )


def finalize_missed_occurrence(occurrence):
    """
    Populate fields required for a MISSED occurrence.

    The occurrence is marked missed at its grace deadline.
    """
    if occurrence["status"] != "MISSED":
        raise ValueError("Expected a MISSED occurrence")

    result = dict(occurrence)

    result["matched_reading_id"] = None
    result["completed_at"] = None
    result["missed_at"] = result["grace_deadline_at"]
    result["last_evaluated_at"] = result["grace_deadline_at"]

    return result



def finalize_completed_occurrence(
    occurrence, reading_id, reading
):
    """
    Link a COMPLETED occurrence to an existing vital reading.

    The caller must ensure the reading belongs to the
    correct patient and vital type.
    """
    from datetime import datetime

    if occurrence["status"] != "COMPLETED":
        raise ValueError("Expected a COMPLETED occurrence")

    if reading_id is None:
        raise ValueError("A completed occurrence requires a reading ID")

    due_at = datetime.fromisoformat(occurrence["due_at"])
    completed_at = datetime.fromisoformat(reading["received_at"])

    if completed_at < due_at:
        raise ValueError("Reading cannot complete a future occurrence")

    result = dict(occurrence)

    result["matched_reading_id"] = reading_id
    result["completed_at"] = reading["received_at"]
    result["missed_at"] = None
    result["last_evaluated_at"] = reading["received_at"]

    return result


def generate_completed_reading_pair(
    occurrence, schedule_info, reading_id, rng
):
    """
    Generate a vital reading and its completed occurrence.

    reading_id is a temporary identifier during generation.
    Actual PostgreSQL IDs must be reconciled during loading.
    """
    from datetime import datetime

    if occurrence["status"] != "COMPLETED":
        raise ValueError("Occurrence must be COMPLETED")

    if not isinstance(reading_id, int) or reading_id <= 0:
        raise ValueError("reading_id must be a positive integer")

    recorded_at = datetime.fromisoformat(
        occurrence["due_at"]
    )

    reading = generate_vital_reading_record(
        schedule_info, recorded_at, rng
    )

    if reading["patient_id"] != schedule_info["patient_id"]:
        raise ValueError("Patient mismatch")

    if reading["vital_type_id"] != schedule_info["vital_type_id"]:
        raise ValueError("Vital type mismatch")

    completed = finalize_completed_occurrence(
        occurrence, reading_id, reading
    )

    if datetime.fromisoformat(
        completed["completed_at"]
    ) > datetime.fromisoformat(
        occurrence["grace_deadline_at"]
    ):
        raise ValueError("Reading completed after grace deadline")

    return reading, completed


def iter_reading_ids(start_id=1):
    """
    Generate sequential temporary reading IDs.

    These IDs are used for synthetic-data preparation.
    PostgreSQL identity values must be reconciled during loading.
    """
    if not isinstance(start_id, int) or start_id <= 0:
        raise ValueError("start_id must be a positive integer")

    current_id = start_id

    while True:
        yield current_id
        current_id += 1



def iter_scheduled_reading_records(
    occurrences, schedule_lookup, reading_ids, rng
):
    """
    Stream scheduled occurrences with their vital readings.

    Yields (reading, occurrence) pairs.
    For MISSED occurrences, reading is None.

    Reading IDs are temporary and must be reconciled
    with PostgreSQL identity values during loading.
    """
    for occurrence in occurrences:
        status = occurrence["status"]

        if status == "MISSED":
            finalized = finalize_missed_occurrence(occurrence)
            yield None, finalized

        elif status == "COMPLETED":
            schedule_id = occurrence["schedule_id"]
            schedule_info = schedule_lookup[schedule_id]

            reading_id = next(reading_ids)

            reading, finalized = generate_completed_reading_pair(
                occurrence,
                schedule_info,
                reading_id,
                rng,
            )

            yield reading, finalized

        else:
            raise ValueError(
                f"Unsupported occurrence status: {status}"
            )


def allocate_numeric_unscheduled_readings(
    occurrence_counts, total_extra
):
    """
    Allocate extra readings across numeric vital types 2–7,
    proportionally to their scheduled occurrence counts.
    """
    vital_types = range(2, 8)

    if not isinstance(total_extra, int) or total_extra < 0:
        raise ValueError("total_extra must be a nonnegative integer")

    weights = {
        vital_type: occurrence_counts[vital_type]
        for vital_type in vital_types
    }

    total_weight = sum(weights.values())

    if total_weight <= 0:
        raise ValueError("Total occurrence weight must be positive")

    exact = {
        vital_type: total_extra * weights[vital_type] / total_weight
        for vital_type in vital_types
    }

    allocation = {
        vital_type: int(exact[vital_type])
        for vital_type in vital_types
    }

    remaining = total_extra - sum(allocation.values())

    ranked = sorted(
        vital_types,
        key=lambda t: (-(exact[t] - allocation[t]), t)
    )

    for vital_type in ranked[:remaining]:
        allocation[vital_type] += 1

    return allocation


def generate_unscheduled_numeric_reading(
    patient_id, vital_type_id, recorded_at, rng
):
    """
    Generate an unscheduled manual numeric vital reading.

    Supported vital types: 2 through 7.
    No scheduled occurrence is created.
    """
    if vital_type_id not in range(2, 8):
        raise ValueError(
            "Unscheduled numeric readings require vital types 2–7"
        )

    if not isinstance(patient_id, int) or patient_id <= 0:
        raise ValueError("patient_id must be a positive integer")

    schedule_info = {
        "patient_id": patient_id,
        "vital_type_id": vital_type_id,
        "device_id": None,
        "source": "MANUAL",
    }

    return generate_vital_reading_record(
        schedule_info, recorded_at, rng
    )


def iter_unscheduled_numeric_readings(
    allocation, patient_ids, start_date, end_date, seed=42
):
    """
    Stream unscheduled numeric readings for vital types 2–7.

    Dates are inclusive. Each reading is a manual entry.
    """
    import random
    from datetime import datetime, time, timedelta, timezone

    rng = random.Random(seed)
    patient_ids = tuple(patient_ids)

    if not patient_ids:
        raise ValueError("At least one patient is required")

    if start_date > end_date:
        raise ValueError("start_date cannot exceed end_date")

    if set(allocation) != set(range(2, 8)):
        raise ValueError("Allocation must contain vital types 2–7")

    if any(
        not isinstance(count, int) or count < 0
        for count in allocation.values()
    ):
        raise ValueError("Allocation counts must be nonnegative integers")

    start = datetime.combine(
        start_date, time.min, tzinfo=timezone.utc
    )
    end_exclusive = datetime.combine(
        end_date + timedelta(days=1),
        time.min,
        tzinfo=timezone.utc,
    )

    total_seconds = int(
        (end_exclusive - start).total_seconds()
    )

    for vital_type_id in sorted(allocation):
        for _ in range(allocation[vital_type_id]):
            patient_id = rng.choice(patient_ids)

            recorded_at = start + timedelta(
                seconds=rng.randrange(total_seconds)
            )

            yield generate_unscheduled_numeric_reading(
                patient_id,
                vital_type_id,
                recorded_at,
                rng,
            )



def generate_blood_pressure_detail(rng):
    """
    Generate realistic synthetic systolic and diastolic
    blood pressure values in mmHg.

    The reading_id will be assigned when the detail
    record is linked to its vital_reading.
    """
    systolic = round(rng.gauss(120, 15))
    systolic = max(90, min(180, systolic))

    diastolic = round(rng.gauss(80, 10))
    diastolic = max(50, min(120, diastolic))

    if diastolic >= systolic:
        diastolic = systolic - 10

    return {
        "systolic": systolic,
        "diastolic": diastolic,
    }


def build_blood_pressure_detail_record(reading_id, rng):
    """
    Build a blood_pressure_detail record linked to
    a blood pressure vital_reading.

    The reading ID is temporary during generation
    and must be reconciled during database loading.
    """
    if not isinstance(reading_id, int) or reading_id <= 0:
        raise ValueError("reading_id must be a positive integer")

    values = generate_blood_pressure_detail(rng)

    return {
        "reading_id": reading_id,
        "vital_type_id": 1,
        "systolic": values["systolic"],
        "diastolic": values["diastolic"],
    }


def generate_blood_pressure_reading_pair(
    schedule_info, recorded_at, reading_id, rng
):
    """
    Generate a blood pressure vital_reading and its
    corresponding blood_pressure_detail record.

    reading_id is a temporary identifier that must be
    reconciled with PostgreSQL during loading.
    """
    if schedule_info["vital_type_id"] != 1:
        raise ValueError("Expected blood pressure vital type 1")

    if not isinstance(reading_id, int) or reading_id <= 0:
        raise ValueError("reading_id must be a positive integer")

    reading = generate_vital_reading_record(
        schedule_info, recorded_at, rng
    )

    detail = build_blood_pressure_detail_record(
        reading_id, rng
    )

    return reading, detail


def iter_unscheduled_blood_pressure_readings(
    count, patient_ids, start_date, end_date,
    reading_ids, seed=42
):
    """
    Stream unscheduled manual blood pressure readings.

    Yields (reading, detail) pairs.
    Detail records use temporary reading IDs.
    """
    import random
    from datetime import datetime, time, timedelta, timezone

    if not isinstance(count, int) or count < 0:
        raise ValueError("count must be a nonnegative integer")

    patient_ids = tuple(patient_ids)

    if not patient_ids:
        raise ValueError("At least one patient is required")

    if start_date > end_date:
        raise ValueError("start_date cannot exceed end_date")

    rng = random.Random(seed)

    start = datetime.combine(
        start_date, time.min, tzinfo=timezone.utc
    )

    end_exclusive = datetime.combine(
        end_date + timedelta(days=1),
        time.min,
        tzinfo=timezone.utc,
    )

    total_seconds = int(
        (end_exclusive - start).total_seconds()
    )

    for _ in range(count):
        patient_id = rng.choice(patient_ids)

        recorded_at = start + timedelta(
            seconds=rng.randrange(total_seconds)
        )

        schedule_info = {
            "patient_id": patient_id,
            "vital_type_id": 1,
            "device_id": None,
            "source": "MANUAL",
        }

        reading_id = next(reading_ids)

        yield generate_blood_pressure_reading_pair(
            schedule_info,
            recorded_at,
            reading_id,
            rng,
        )


def generate_step_aggregate_detail(reading_id, activity_date, rng):
    """
    Generate a synthetic step_aggregate record.

    reading_id is a temporary identifier that must be
    reconciled with PostgreSQL during loading.
    """
    if not isinstance(reading_id, int) or reading_id <= 0:
        raise ValueError("reading_id must be a positive integer")

    total_steps = round(rng.gauss(7500, 2500))
    total_steps = max(0, min(25000, total_steps))

    completeness_status = rng.choices(
        ["COMPLETE", "PARTIAL"],
        weights=[85, 15],
        k=1,
    )[0]

    activity_type = rng.choices(
        ["WALKING", "RUNNING", "MIXED"],
        weights=[70, 10, 20],
        k=1,
    )[0]

    return {
        "reading_id": reading_id,
        "vital_type_id": 8,
        "activity_date": activity_date.isoformat(),
        "total_steps": total_steps,
        "completeness_status": completeness_status,
        "activity_type": activity_type,
    }


def generate_step_reading_pair(
    schedule_info, recorded_at, reading_id, rng
):
    """
    Generate a steps vital_reading and its
    corresponding step_aggregate detail record.

    reading_id is temporary until PostgreSQL loading.
    """
    if schedule_info["vital_type_id"] != 8:
        raise ValueError("Expected steps vital type 8")

    if not isinstance(reading_id, int) or reading_id <= 0:
        raise ValueError("reading_id must be a positive integer")

    reading = generate_vital_reading_record(
        schedule_info, recorded_at, rng
    )

    detail = generate_step_aggregate_detail(
        reading_id,
        recorded_at.date(),
        rng,
    )

    return reading, detail


def iter_unscheduled_step_readings(
    count, patient_ids, start_date, end_date,
    reading_ids, seed=42
):
    """
    Stream unscheduled manual steps readings.

    Yields (reading, detail) pairs.
    Reading IDs are temporary until PostgreSQL loading.
    """
    import random
    from datetime import datetime, time, timedelta, timezone

    if not isinstance(count, int) or count < 0:
        raise ValueError("count must be a nonnegative integer")

    patient_ids = tuple(patient_ids)

    if not patient_ids:
        raise ValueError("At least one patient is required")

    if start_date > end_date:
        raise ValueError("start_date cannot exceed end_date")

    rng = random.Random(seed)

    start = datetime.combine(
        start_date, time.min, tzinfo=timezone.utc
    )

    end_exclusive = datetime.combine(
        end_date + timedelta(days=1),
        time.min,
        tzinfo=timezone.utc,
    )

    total_seconds = int(
        (end_exclusive - start).total_seconds()
    )

    for _ in range(count):
        patient_id = rng.choice(patient_ids)

        recorded_at = start + timedelta(
            seconds=rng.randrange(total_seconds)
        )

        schedule_info = {
            "patient_id": patient_id,
            "vital_type_id": 8,
            "device_id": None,
            "source": "MANUAL",
        }

        reading_id = next(reading_ids)

        yield generate_step_reading_pair(
            schedule_info,
            recorded_at,
            reading_id,
            rng,
        )


def generate_sleep_session_detail(
    reading_id, sleep_end, rng, session_type=None
):
    """
    Generate a synthetic sleep session ending at sleep_end.

    PostgreSQL calculates duration_minutes automatically.
    reading_id is temporary until database loading.
    """
    from datetime import timedelta

    if not isinstance(reading_id, int) or reading_id <= 0:
        raise ValueError("reading_id must be a positive integer")

    if session_type is None:
        session_type = rng.choices(
            ["NIGHT", "NAP"],
            weights=[90, 10],
            k=1,
        )[0]

    if session_type not in {"NIGHT", "NAP"}:
        raise ValueError("Invalid sleep session type")

    if session_type == "NIGHT":
        duration = round(rng.gauss(450, 60))
        duration = max(240, min(600, duration))
    else:
        duration = round(rng.gauss(45, 20))
        duration = max(15, min(120, duration))

    sleep_start = sleep_end - timedelta(minutes=duration)

    return {
        "reading_id": reading_id,
        "vital_type_id": 9,
        "sleep_start": sleep_start.isoformat(),
        "sleep_end": sleep_end.isoformat(),
        "session_type": session_type,
        "interruption_details": None,
    }


def generate_sleep_reading_pair(
    schedule_info, sleep_end, reading_id, rng,
    session_type=None
):
    """
    Generate a sleep vital_reading and its
    corresponding sleep_session detail record.

    The vital reading is recorded when the sleep
    session ends. IDs are temporary until loading.
    """
    if schedule_info["vital_type_id"] != 9:
        raise ValueError("Expected sleep vital type 9")

    if not isinstance(reading_id, int) or reading_id <= 0:
        raise ValueError("reading_id must be a positive integer")

    reading = generate_vital_reading_record(
        schedule_info, sleep_end, rng
    )

    detail = generate_sleep_session_detail(
        reading_id, sleep_end, rng,
        session_type=session_type,
    )

    return reading, detail


def iter_unscheduled_sleep_readings(
    count, patient_ids, start_date, end_date,
    reading_ids, seed=42
):
    """
    Stream unscheduled manual sleep readings.

    Yields (reading, detail) pairs.
    Reading IDs are temporary until PostgreSQL loading.
    """
    import random
    from datetime import datetime, time, timedelta, timezone

    if not isinstance(count, int) or count < 0:
        raise ValueError("count must be a nonnegative integer")

    patient_ids = tuple(patient_ids)

    if not patient_ids:
        raise ValueError("At least one patient is required")

    if start_date > end_date:
        raise ValueError("start_date cannot exceed end_date")

    rng = random.Random(seed)

    start = datetime.combine(
        start_date, time.min, tzinfo=timezone.utc
    )

    end_exclusive = datetime.combine(
        end_date + timedelta(days=1),
        time.min,
        tzinfo=timezone.utc,
    )

    total_seconds = int(
        (end_exclusive - start).total_seconds()
    )

    for _ in range(count):
        patient_id = rng.choice(patient_ids)

        session_type = rng.choices(
            ["NIGHT", "NAP"],
            weights=[90, 10],
            k=1,
        )[0]

        day_offset = rng.randrange(
            (end_date - start_date).days + 1
        )

        if session_type == "NIGHT":
            hour = rng.randrange(5, 10)
        else:
            hour = rng.randrange(13, 18)

        minute = rng.randrange(60)

        sleep_end = start + timedelta(
            days=day_offset,
            hours=hour,
            minutes=minute,
        )

        schedule_info = {
            "patient_id": patient_id,
            "vital_type_id": 9,
            "device_id": None,
            "source": "MANUAL",
        }

        reading_id = next(reading_ids)

        yield generate_sleep_reading_pair(
            schedule_info,
            sleep_end,
            reading_id,
            rng,
            session_type=session_type,
        )



def iter_nonoverlapping_sleep_readings(
    count, patient_ids, start_date, end_date,
    reading_ids, seed=42, existing_sessions=None
):
    """
    Generate unscheduled sleep readings without
    overlapping sessions for the same patient.

    Yields (vital_reading, sleep_session) pairs.
    """
    import random
    from collections import defaultdict
    from datetime import datetime, time, timedelta, timezone

    rng = random.Random(seed)
    patient_ids = tuple(patient_ids)

    if count < 0 or not patient_ids:
        raise ValueError("Invalid count or patient list")

    if start_date > end_date:
        raise ValueError("Invalid observation dates")

    sessions_by_patient = defaultdict(list)

    # Include existing scheduled sleep intervals so that
    # newly generated sessions do not overlap with them.
    if existing_sessions is not None:
        for patient_id, intervals in existing_sessions.items():
            for sleep_start, sleep_end in intervals:
                if isinstance(sleep_start, str):
                    sleep_start = datetime.fromisoformat(sleep_start)
                if isinstance(sleep_end, str):
                    sleep_end = datetime.fromisoformat(sleep_end)

                if sleep_start >= sleep_end:
                    raise ValueError(
                        "Existing sleep session has an invalid interval"
                    )

                sessions_by_patient[patient_id].append(
                    (sleep_start, sleep_end)
                )

    total_days = (end_date - start_date).days + 1

    generated = 0
    attempts = 0
    max_attempts = max(1000, count * 100)

    while generated < count:
        attempts += 1

        if attempts > max_attempts:
            raise RuntimeError(
                "Unable to generate enough nonoverlapping "
                "sleep sessions within the observation window"
            )

        patient_id = rng.choice(patient_ids)
        day_offset = rng.randrange(total_days)

        session_type = rng.choices(
            ["NIGHT", "NAP"],
            weights=[90, 10],
            k=1,
        )[0]

        if session_type == "NIGHT":
            hour = rng.randrange(5, 10)
            duration = max(
                240, min(600, round(rng.gauss(450, 60)))
            )
        else:
            hour = rng.randrange(13, 18)
            duration = max(
                15, min(120, round(rng.gauss(45, 20)))
            )

        minute = rng.randrange(60)

        sleep_end = datetime.combine(
            start_date + timedelta(days=day_offset),
            time(hour, minute),
            tzinfo=timezone.utc,
        )

        sleep_start = sleep_end - timedelta(
            minutes=duration
        )

        # Keep NIGHT sleep starts within 8 PM–2 AM.
        if session_type == "NIGHT":
            valid_start = (
                sleep_start.hour >= 20
                or sleep_start.hour < 2
            )

            if not valid_start:
                continue

        existing = sessions_by_patient[patient_id]

        overlaps = any(
            sleep_start < existing_end
            and sleep_end > existing_start
            for existing_start, existing_end in existing
        )

        if overlaps:
            continue

        existing.append((sleep_start, sleep_end))

        reading_id = next(reading_ids)

        schedule_info = {
            "patient_id": patient_id,
            "vital_type_id": 9,
            "device_id": None,
            "source": "MANUAL",
        }

        reading = generate_vital_reading_record(
            schedule_info, sleep_end, rng
        )

        detail = {
            "reading_id": reading_id,
            "vital_type_id": 9,
            "sleep_start": sleep_start.isoformat(),
            "sleep_end": sleep_end.isoformat(),
            "session_type": session_type,
            "interruption_details": None,
        }

        generated += 1
        yield reading, detail


def generate_scheduled_reading_detail(
    reading, reading_id, rng
):
    """
    Generate the required detail record for a
    completed scheduled vital reading.

    Returns (detail_table, detail_record), or
    (None, None) for numeric vital types 2–7.
    """
    from datetime import datetime

    vital_type_id = reading["vital_type_id"]

    if vital_type_id == 1:
        detail = build_blood_pressure_detail_record(
            reading_id, rng
        )
        return "blood_pressure_detail", detail

    if vital_type_id == 8:
        recorded_at = datetime.fromisoformat(
            reading["recorded_at"]
        )

        detail = generate_step_aggregate_detail(
            reading_id,
            recorded_at.date(),
            rng,
        )
        return "step_aggregate", detail


    if vital_type_id == 9:
        sleep_end = datetime.fromisoformat(
            reading["recorded_at"]
        )

        detail = generate_sleep_session_detail(
            reading_id,
            sleep_end,
            rng,
            session_type="NIGHT",
        )

        # Scheduled sleep ends at 08:00 UTC.
        # Keep NIGHT sleep starts between 20:00 and 02:00.
        duration_minutes = rng.randint(420, 600)

        sleep_start = sleep_end - timedelta(
            minutes=duration_minutes
        )

        detail["sleep_start"] = sleep_start.isoformat()

        return "sleep_session", detail


    if 2 <= vital_type_id <= 7:
        return None, None

    raise ValueError(
        f"Unsupported vital type: {vital_type_id}"
    )


def iter_scheduled_readings_with_details(
    occurrences, schedule_lookup, reading_ids, rng
):
    """
    Stream scheduled readings, occurrences, and details.

    Yields (reading, occurrence, detail_info).

    detail_info is (table_name, detail_record) when
    a detail table is required, otherwise None.
    """
    for reading, occurrence in iter_scheduled_reading_records(
        occurrences, schedule_lookup, reading_ids, rng
    ):
        if reading is None:
            yield None, occurrence, None
            continue

        reading_id = occurrence["matched_reading_id"]

        table_name, detail = generate_scheduled_reading_detail(
            reading, reading_id, rng
        )

        detail_info = (
            (table_name, detail)
            if table_name is not None
            else None
        )

        yield reading, occurrence, detail_info


def iter_scheduled_readings_with_ids(
    occurrences, schedule_lookup, reading_ids, rng
):
    """
    Stream scheduled readings with temporary reading IDs.

    Yields (reading, occurrence, detail_info).
    Completed readings include reading_id.
    Missed occurrences have reading=None.
    """
    for reading, occurrence, detail_info in (
        iter_scheduled_readings_with_details(
            occurrences, schedule_lookup, reading_ids, rng
        )
    ):
        if reading is not None:
            reading_id = occurrence["matched_reading_id"]

            reading = {
                "reading_id": reading_id,
                **reading,
            }

            if detail_info is not None:
                table_name, detail = detail_info

                if detail["reading_id"] != reading_id:
                    raise ValueError(
                        "Reading/detail ID mismatch"
                    )

        yield reading, occurrence, detail_info


READING_CONTEXT_OPTIONS = {
    1: {
        "POSTURE": ["SEATED", "STANDING"],
        "ACTIVITY_STATE": ["RESTING", "POST_EXERCISE"],
        "MEASUREMENT_ATTEMPT": ["INITIAL", "REPEAT"],
    },
    2: {
        "ACTIVITY_STATE": [
            "RESTING", "WALKING", "EXERCISING", "SLEEPING"
        ],
    },
    4: {
        "MEAL_TIMING": [
            "FASTING", "PRE_MEAL", "POST_MEAL", "BEDTIME"
        ],
    },
    5: {
        "MEASUREMENT_SITE": [
            "ORAL", "AXILLARY", "TYMPANIC", "TEMPORAL"
        ],
    },
    6: {
        "TIME_OF_DAY": ["MORNING", "EVENING"],
        "MEAL_STATE": ["BEFORE_MEAL", "AFTER_MEAL"],
        "CLOTHING": ["CLOTHED", "UNCLOTHED"],
    },
    7: {
        "ACTIVITY_STATE": [
            "RESTING", "SLEEPING", "EXERCISING"
        ],
    },
}


def generate_reading_context_records(
    reading_id, vital_type_id, rng, context_count=None
):
    """
    Generate valid context records for a vital reading.

    Context IDs are assigned by PostgreSQL.
    A reading can have at most one record per context type.
    """
    options = READING_CONTEXT_OPTIONS.get(vital_type_id, {})

    if context_count is None:
        context_count = len(options)

    if not 0 <= context_count <= len(options):
        raise ValueError(
            "Invalid context count for vital type"
        )

    selected_types = rng.sample(
        list(options), context_count
    )

    return [
        {
            "reading_id": reading_id,
            "context_type": context_type,
            "context_value": rng.choice(
                options[context_type]
            ),
        }
        for context_type in selected_types
    ]


def iter_reading_context_records(
    readings,
    context_allocation,
    seed=42,
):
    """
    Stream reading-context records using exact per-vital-type quotas.

    readings:
        Iterable of vital-reading dictionaries.

    context_allocation:
        Dictionary mapping vital_type_id to a dictionary of
        context-count quotas, such as {0: 12013, 1: 74007, 2: 20000}.

    Yields:
        Individual reading_context dictionaries.
    """
    import random

    rng = random.Random(seed)

    remaining = {
        vital_type_id: dict(quotas)
        for vital_type_id, quotas in context_allocation.items()
    }

    for reading in readings:
        vital_type_id = reading["vital_type_id"]

        if vital_type_id not in remaining:
            continue

        quotas = remaining[vital_type_id]
        available_counts = [
            count
            for count, quota in sorted(quotas.items())
            if quota > 0
        ]

        if not available_counts:
            raise ValueError(
                f"Context quotas exhausted for vital type "
                f"{vital_type_id}"
            )

        weights = [quotas[count] for count in available_counts]

        context_count = rng.choices(
            available_counts,
            weights=weights,
            k=1,
        )[0]

        quotas[context_count] -= 1

        if context_count == 0:
            continue

        yield from generate_reading_context_records(
            reading_id=reading["reading_id"],
            vital_type_id=vital_type_id,
            rng=rng,
            context_count=context_count,
        )

    if any(
        quota != 0
        for quotas in remaining.values()
        for quota in quotas.values()
    ):
        raise ValueError(
            "Not all reading-context allocation quotas were consumed"
        )


def iter_unscheduled_readings_with_ids(
    records, reading_ids, has_detail
):
    """
    Attach temporary reading IDs to unscheduled readings.

    records:
        Iterable of reading dictionaries, or
        (reading, detail) pairs.

    reading_ids:
        Shared iterator used across all reading generators.

    has_detail:
        True for blood pressure, steps, and sleep.
        False for numeric readings.

    Yields:
        (reading, detail) pairs with reading_id attached.
        detail is None for numeric readings.
    """
    for record in records:
        if has_detail:
            reading, detail = record
            reading_id = detail["reading_id"]
        else:
            reading = record
            detail = None
            reading_id = next(reading_ids)

        if "reading_id" in reading:
            raise ValueError(
                "Reading already contains a reading_id"
            )

        reading = {
            "reading_id": reading_id,
            **reading,
        }

        yield reading, detail



def iter_combined_reading_records(
    scheduled_records,
    unscheduled_record_groups,
    existing_sleep_sessions=None,
):
    """
    Combine scheduled and unscheduled reading streams.

    Optionally collect completed scheduled sleep intervals
    before processing unscheduled readings.
    """
    for reading, occurrence, detail_info in scheduled_records:
        if existing_sleep_sessions is not None:
            collect_scheduled_sleep_sessions(
                reading,
                detail_info,
                existing_sleep_sessions,
            )

        yield reading, occurrence, detail_info

    for table_name, records in unscheduled_record_groups:
        for reading, detail in records:
            detail_info = (
                (table_name, detail)
                if detail is not None
                else None
            )

            yield reading, None, detail_info



def collect_scheduled_sleep_sessions(
    reading,
    detail_info,
    existing_sessions,
):
    """
    Track completed scheduled sleep intervals by patient.

    existing_sessions is a dictionary mapping patient_id
    to a list of (sleep_start, sleep_end) tuples.
    """
    from datetime import datetime

    if reading is None or reading["vital_type_id"] != 9:
        return

    if detail_info is None:
        raise ValueError("Sleep reading is missing sleep_session detail")

    table_name, detail = detail_info

    if table_name != "sleep_session":
        raise ValueError("Unexpected detail table for sleep reading")

    sleep_start = datetime.fromisoformat(detail["sleep_start"])
    sleep_end = datetime.fromisoformat(detail["sleep_end"])

    if sleep_start >= sleep_end:
        raise ValueError("Invalid sleep session interval")

    existing_sessions.setdefault(
        reading["patient_id"], []
    ).append((sleep_start, sleep_end))



def iter_readings_only(combined_records):
    """
    Extract vital readings from the unified record stream.

    Skips missed scheduled occurrences because they
    do not have associated vital readings.
    """
    for reading, occurrence, detail_info in combined_records:
        if reading is not None:
            yield reading


def iter_combined_records_with_context(
    combined_records,
    context_allocation,
    seed=42,
):
    """
    Generate context records alongside combined reading records.

    Yields:
        (reading, occurrence, detail_info, context_records)

    Processes the combined stream only once.
    """
    import random

    rng = random.Random(seed)

    remaining = {
        vital_type_id: dict(quotas)
        for vital_type_id, quotas in context_allocation.items()
    }

    for reading, occurrence, detail_info in combined_records:
        context_records = []

        if reading is not None:
            vital_type_id = reading["vital_type_id"]

            if vital_type_id in remaining:
                quotas = remaining[vital_type_id]

                available_counts = [
                    count
                    for count, quota in sorted(quotas.items())
                    if quota > 0
                ]

                if not available_counts:
                    raise ValueError(
                        f"No context quota remaining for vital type "
                        f"{vital_type_id}"
                    )

                weights = [
                    quotas[count] for count in available_counts
                ]

                context_count = rng.choices(
                    available_counts,
                    weights=weights,
                    k=1,
                )[0]

                quotas[context_count] -= 1

                if context_count > 0:
                    context_records = generate_reading_context_records(
                        reading["reading_id"],
                        vital_type_id,
                        rng,
                        context_count,
                    )

        yield (
            reading,
            occurrence,
            detail_info,
            context_records,
        )

    if any(
        quota != 0
        for quotas in remaining.values()
        for quota in quotas.values()
    ):
        raise ValueError(
            "Not all reading-context allocation quotas were consumed"
        )
