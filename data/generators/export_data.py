
import csv
from pathlib import Path


CSV_TABLE_FIELDS = {
    "monitoring_plan": [
        "plan_id",
        "patient_id",
        "clinician_id",
        "plan_name",
        "start_date",
        "end_date",
        "status",
    ],
    "monitoring_schedule": [
        "schedule_id",
        "plan_id",
        "vital_type_id",
        "frequency_type",
        "scheduled_time",
        "days_of_week",
        "interval_minutes",
        "grace_period_minutes",
        "escalation_delay_minutes",
        "expected_source",
        "device_id",
        "schedule_status",
    ],
    "vital_reading": [
        "reading_id",
        "patient_id",
        "vital_type_id",
        "device_id",
        "numeric_value",
        "raw_value",
        "original_unit",
        "recorded_at",
        "received_at",
        "source",
        "quality_status",
        "external_event_id",
    ],
    "blood_pressure_detail": [
        "reading_id",
        "vital_type_id",
        "systolic",
        "diastolic",
    ],
    "step_aggregate": [
        "reading_id",
        "vital_type_id",
        "activity_date",
        "total_steps",
        "completeness_status",
        "activity_type",
    ],
    "sleep_session": [
        "reading_id",
        "vital_type_id",
        "sleep_start",
        "sleep_end",
        "session_type",
        "interruption_details",
    ],
    "reading_context": [
        "reading_id",
        "context_type",
        "context_value",
    ],
    "scheduled_reading_occurrence": [
        "schedule_id",
        "due_at",
        "grace_deadline_at",
        "status",
        "matched_reading_id",
        "completed_at",
        "missed_at",
        "last_evaluated_at",
    ],
}


def export_to_csv(records, output_path, fieldnames):
    """
    Export records to CSV without loading the entire
    dataset into memory.

    records: iterable or generator of dictionaries
    output_path: destination CSV file
    fieldnames: ordered list of CSV column names
    """
    output_path = Path(output_path)

    # Create the output directory if necessary.
    output_path.parent.mkdir(parents=True, exist_ok=True)

    row_count = 0

    with output_path.open(
        "w", newline="", encoding="utf-8"
    ) as csv_file:

        writer = csv.DictWriter(
            csv_file,
            fieldnames=fieldnames,
            extrasaction="raise",
        )

        writer.writeheader()

        for record in records:
            writer.writerow(record)
            row_count += 1

    return row_count


def export_multiple_tables(record_groups, output_dir, table_fields):
    """
    Export records from multiple table streams into CSV files.

    record_groups:
        Iterable of (table_name, record) pairs.

    table_fields:
        Dictionary mapping table names to CSV column lists.

    Returns:
        Dictionary containing the number of exported rows
        for each table.
    """
    from contextlib import ExitStack

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    counts = {
        table_name: 0
        for table_name in table_fields
    }

    with ExitStack() as stack:
        writers = {}

        for table_name, fieldnames in table_fields.items():
            file_handle = stack.enter_context(
                (output_dir / f"{table_name}.csv").open(
                    "w",
                    newline="",
                    encoding="utf-8",
                )
            )

            writer = csv.DictWriter(
                file_handle,
                fieldnames=fieldnames,
                extrasaction="raise",
            )

            writer.writeheader()
            writers[table_name] = writer

        for table_name, record in record_groups:
            if table_name not in writers:
                raise ValueError(
                    f"Unknown export table: {table_name}"
                )

            writers[table_name].writerow(record)
            counts[table_name] += 1

    return counts


def iter_export_records(combined_records):
    """
    Convert unified reading records into table-specific records.

    Input:
        (reading, occurrence, detail_info, context_records)

    Output:
        (table_name, record)
    """
    for reading, occurrence, detail_info, context_records in combined_records:

        if reading is not None:
            yield "vital_reading", reading

        if occurrence is not None:
            yield "scheduled_reading_occurrence", occurrence

        if detail_info is not None:
            table_name, detail = detail_info
            yield table_name, detail

        for context in context_records:
            yield "reading_context", context


def format_postgres_integer_array(value):
    """
    Format a Python integer list as a PostgreSQL array literal.

    None -> None
    [1, 5] -> "{1,5}"
    [] -> "{}"
    """
    if value is None:
        return None

    if not isinstance(value, (list, tuple)):
        raise TypeError("Expected a list, tuple, or None")

    if not all(type(item) is int for item in value):
        raise ValueError("Array elements must be integers")

    return "{" + ",".join(str(item) for item in value) + "}"


def prepare_monitoring_schedule_for_export(schedule):
    """
    Prepare a monitoring schedule for PostgreSQL CSV export.

    Converts days_of_week into PostgreSQL SMALLINT[]
    format without modifying the original record.
    """
    record = dict(schedule)

    record["days_of_week"] = format_postgres_integer_array(
        record.get("days_of_week")
    )

    return {
        column: record[column]
        for column in CSV_TABLE_FIELDS["monitoring_schedule"]
    }
