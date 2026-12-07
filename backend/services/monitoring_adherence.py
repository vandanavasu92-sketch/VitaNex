"""Shared historical monitoring adherence queries."""

def calculate_monitoring_adherence(
    cur,
    start,
    end,
    *,
    patient_id=None,
    clinician_id=None,
    vital_type_id=None,
):
    """Calculate occurrence-weighted adherence under existing RLS.

    The caller must establish the authorized database role,
    identity context and UTC time zone before calling this function.
    """
    if (patient_id is None) == (clinician_id is None):
        raise ValueError(
            "Exactly one adherence scope is required."
        )

    if patient_id is not None:
        scope = "p.patient_id = %s"
        identity = patient_id
        patient_join = ""
    else:
        scope = "pt.clinician_id = %s"
        identity = clinician_id
        patient_join = (
            "JOIN public.patient pt "
            "ON pt.patient_id = p.patient_id"
        )

    vital_filter = ""
    params = [identity, start, end]

    if vital_type_id is not None:
        vital_filter = "AND s.vital_type_id = %s"
        params.append(vital_type_id)

    cur.execute(
        f"""
        WITH authorized_schedules AS MATERIALIZED (
            SELECT s.schedule_id
            FROM public.monitoring_plan p
            {patient_join}
            JOIN public.monitoring_schedule s
                USING (plan_id)
            WHERE {scope}
        )
        SELECT
            COALESCE(sum(x.completed), 0)::bigint
                AS completed,
            COALESCE(sum(x.missed), 0)::bigint
                AS missed,
            COALESCE(sum(x.pending_due), 0)::bigint
                AS pending_due
        FROM authorized_schedules a
        JOIN public.monitoring_schedule s
            USING (schedule_id)
        CROSS JOIN LATERAL (
            SELECT
                count(*) FILTER (
                    WHERE o.status = 'COMPLETED'
                ) AS completed,
                count(*) FILTER (
                    WHERE o.status = 'MISSED'
                ) AS missed,
                count(*) FILTER (
                    WHERE o.status = 'PENDING'
                ) AS pending_due
            FROM public.scheduled_reading_occurrence o
            WHERE o.schedule_id = a.schedule_id
              AND o.status <> 'CANCELLED'
              AND o.due_at >= %s::date
              AND o.due_at < (%s::date + 1)
              AND o.due_at <= CURRENT_TIMESTAMP
        ) x
        WHERE TRUE
        {vital_filter}
        """,
        tuple(params),
    )

    counts = cur.fetchone()
    evaluated = counts["completed"] + counts["missed"]

    return {
        "from_date": start,
        "to_date": end,
        **counts,
        "evaluated": evaluated,
        "percentage": (
            round(100 * counts["completed"] / evaluated, 2)
            if evaluated else None
        ),
    }
