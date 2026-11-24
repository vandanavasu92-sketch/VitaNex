
"""
Generate the VitaNex synthetic monitoring dataset.

Exports monitoring plans, schedules, readings,
occurrences, detail records, and reading contexts
to PostgreSQL-compatible CSV files.
"""

import random
from collections import Counter
from datetime import date
from pathlib import Path

from data.generators.monitoring_data import (
    generate_monitoring_plans,
    generate_monitoring_schedules,
    select_extended_observation_plans,
    iter_scheduled_occurrences,
    calculate_completion_targets,
    iter_occurrences_with_status,
    build_schedule_patient_lookup,
    iter_scheduled_readings_with_ids,
    iter_reading_ids,
    allocate_numeric_unscheduled_readings,
    iter_unscheduled_blood_pressure_readings,
    iter_unscheduled_numeric_readings,
    iter_unscheduled_step_readings,
    iter_nonoverlapping_sleep_readings,
    iter_unscheduled_readings_with_ids,
    iter_combined_reading_records,
    iter_combined_records_with_context,
)

from data.generators.export_data import (
    CSV_TABLE_FIELDS,
    export_multiple_tables,
    iter_export_records,
    prepare_monitoring_schedule_for_export,
)


OUTPUT_DIR = Path("data/generated")

START_DATE = date(2026, 9, 1)
END_DATE = date(2026, 9, 16)

PATIENT_COUNT = 3000
SEED = 42

EXPECTED_COUNTS = {
    "monitoring_plan": 3000,
    "monitoring_schedule": 23450,
    "vital_reading": 1175055,
    "blood_pressure_detail": 106020,
    "step_aggregate": 53010,
    "sleep_session": 44175,
    "reading_context": 945345,
    "scheduled_reading_occurrence": 1236900,
}

UNSCHEDULED_COUNTS = {
    1: 72005,
    2: 7934,
    3: 330,
    4: 337,
    5: 331,
    6: 85,
    7: 330,
    8: 19183,
    9: 35523,
}

CONTEXT_ALLOCATION = {
    1: {0: 12013, 1: 74007, 2: 20000},
    2: {0: 93470, 1: 731448, 2: 0},
    4: {0: 3966, 1: 31036, 2: 0},
    5: {0: 3900, 1: 30522, 2: 0},
    6: {0: 1003, 1: 7852, 2: 0},
    7: {0: 3895, 1: 30480, 2: 0},
}


def prepare_monitoring_data():
    """
    Prepare synthetic monitoring plans and schedules.

    Assign temporary IDs and identify plans receiving
    the additional observation day.
    """
    patients = [
        {"patient_id": i, "clinician_id": 1 + (i - 1) % 60}
        for i in range(1, PATIENT_COUNT + 1)
    ]

    plans = generate_monitoring_plans(
        patients,
        seed=SEED,
    )

    for plan_id, plan in enumerate(plans, 1):
        plan["plan_id"] = plan_id

    from data.generators.core_data import generate_core_data

    core = generate_core_data()

    schedules = generate_monitoring_schedules(
        plans,
        devices=core["device"],
        seed=SEED,
    )


    plan_lookup = {
        plan["plan_id"]: plan
        for plan in plans
    }

    for schedule_id, schedule in enumerate(schedules, 1):
        schedule["schedule_id"] = schedule_id

        plan = plan_lookup[schedule["plan_id"]]

        schedule["plan_start_date"] = plan["start_date"]
        schedule["plan_end_date"] = plan["end_date"]

    extended_plan_ids = select_extended_observation_plans(
        schedules,
        extra_day=END_DATE,
    )

    return plans, schedules, extended_plan_ids


def prepare_scheduled_reading_stream(
    plans,
    schedules,
    extended_plan_ids,
    reading_ids,
):
    """
    Prepare scheduled occurrences and readings
    without loading the full dataset into memory.
    """

    schedule_types = {
        schedule["schedule_id"]: schedule["vital_type_id"]
        for schedule in schedules
    }

    occurrence_counts = Counter(
        schedule_types[occurrence["schedule_id"]]
        for occurrence in iter_scheduled_occurrences(
            schedules,
            START_DATE,
            extended_plan_ids,
        )
    )

    completion_targets = calculate_completion_targets(
        occurrence_counts,
        completion_rate=0.84,
    )

    schedule_lookup = build_schedule_patient_lookup(
        plans,
        schedules,
    )

    occurrences = iter_scheduled_occurrences(
        schedules,
        START_DATE,
        extended_plan_ids,
    )

    occurrences_with_status = iter_occurrences_with_status(
        occurrences,
        schedule_types,
        completion_targets,
        seed=SEED,
    )

    scheduled_records = iter_scheduled_readings_with_ids(
        occurrences_with_status,
        schedule_lookup,
        reading_ids,
        random.Random(SEED),
    )

    return scheduled_records, occurrence_counts, completion_targets


def prepare_unscheduled_reading_stream(
    reading_ids,
    existing_sleep_sessions,
):
    """
    Prepare unscheduled reading generators.

    Uses the shared reading ID sequence and sleep-session
    tracking to preserve referential integrity.
    """
    patient_ids = list(range(1, PATIENT_COUNT + 1))

    numeric_allocation = {
        vital_type_id: UNSCHEDULED_COUNTS[vital_type_id]
        for vital_type_id in range(2, 8)
    }

    blood_pressure_records = (
        iter_unscheduled_blood_pressure_readings(
            UNSCHEDULED_COUNTS[1],
            patient_ids,
            START_DATE,
            END_DATE,
            reading_ids,
            seed=SEED,
        )
    )

    numeric_records = iter_unscheduled_readings_with_ids(
        iter_unscheduled_numeric_readings(
            numeric_allocation,
            patient_ids,
            START_DATE,
            END_DATE,
            seed=SEED,
        ),
        reading_ids,
        has_detail=False,
    )

    step_records = iter_unscheduled_step_readings(
        UNSCHEDULED_COUNTS[8],
        patient_ids,
        START_DATE,
        END_DATE,
        reading_ids,
        seed=SEED,
    )

    sleep_records = iter_nonoverlapping_sleep_readings(
        UNSCHEDULED_COUNTS[9],
        patient_ids,
        START_DATE,
        END_DATE,
        reading_ids,
        seed=SEED,
        existing_sessions=existing_sleep_sessions,
    )


    def attach_detail_reading_ids(records):
        """
        Copy the reading ID from a detail record
        into its corresponding vital reading.
        """
        for reading, detail in records:
            if detail is None:
                raise ValueError(
                    "Expected a detail record with reading_id"
                )

            reading_id = detail["reading_id"]

            if (
                "reading_id" in reading
                and reading["reading_id"] != reading_id
            ):
                raise ValueError(
                    "Reading and detail IDs do not match"
                )

            reading["reading_id"] = reading_id

            yield reading, detail

    return [
        (
            "blood_pressure_detail",
            attach_detail_reading_ids(blood_pressure_records),
        ),
        ("vital_reading", numeric_records),
        (
            "step_aggregate",
            attach_detail_reading_ids(step_records),
        ),
        (
            "sleep_session",
            attach_detail_reading_ids(sleep_records),
        ),
    ]



def prepare_combined_reading_stream(
    plans,
    schedules,
    extended_plan_ids,
):
    """
    Combine scheduled and unscheduled readings.

    All reading generators share one ID sequence.
    Scheduled sleep sessions are tracked before
    unscheduled sleep sessions are generated.
    """
    reading_ids = iter_reading_ids()
    existing_sleep_sessions = {}

    scheduled_records, occurrence_counts, completion_targets = (
        prepare_scheduled_reading_stream(
            plans,
            schedules,
            extended_plan_ids,
            reading_ids,
        )
    )

    unscheduled_groups = prepare_unscheduled_reading_stream(
        reading_ids,
        existing_sleep_sessions,
    )

    combined_records = iter_combined_reading_records(
        scheduled_records,
        unscheduled_groups,
        existing_sleep_sessions=existing_sleep_sessions,
    )

    return combined_records, occurrence_counts, completion_targets


def prepare_context_reading_stream(
    plans,
    schedules,
    extended_plan_ids,
):
    """
    Combine scheduled and unscheduled readings
    with their allocated reading contexts.
    """
    combined_records, occurrence_counts, completion_targets = (
        prepare_combined_reading_stream(
            plans,
            schedules,
            extended_plan_ids,
        )
    )

    records_with_context = iter_combined_records_with_context(
        combined_records,
        CONTEXT_ALLOCATION,
        seed=SEED,
    )

    return (
        records_with_context,
        occurrence_counts,
        completion_targets,
    )



def generate_dataset(output_dir=OUTPUT_DIR):
    """
    Generate all eight VitaNex monitoring CSV files.

    Records are exported in one streaming pass,
    without loading the complete dataset into memory.
    """
    from itertools import chain

    plans, schedules, extended_plan_ids = (
        prepare_monitoring_data()
    )

    records, occurrence_counts, completion_targets = (
        prepare_context_reading_stream(
            plans,
            schedules,
            extended_plan_ids,
        )
    )

    plan_records = (
        (
            "monitoring_plan",
            {
                field: plan[field]
                for field in CSV_TABLE_FIELDS["monitoring_plan"]
            },
        )
        for plan in plans
    )

    schedule_records = (
        (
            "monitoring_schedule",
            prepare_monitoring_schedule_for_export(schedule),
        )
        for schedule in schedules
    )

    reading_records = iter_export_records(records)

    all_records = chain(
        plan_records,
        schedule_records,
        reading_records,
    )

    counts = export_multiple_tables(
        all_records,
        output_dir,
        CSV_TABLE_FIELDS,
    )

    for table, expected in EXPECTED_COUNTS.items():
        actual = counts.get(table, 0)

        if actual != expected:
            raise ValueError(
                f"{table}: expected {expected:,} "
                f"records, generated {actual:,}"
            )

    return counts
