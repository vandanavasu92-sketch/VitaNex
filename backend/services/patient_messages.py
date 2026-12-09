"""Build notification text from linked records visible to the recipient."""

from datetime import timezone


LEGACY_DEMO_FOLLOW_UP = "Synthetic follow-up task for demonstration."
FOLLOW_UP_DETAILS = {
    "PATIENT_CALL": ("Clinician call", "A clinician call is listed for follow-up."),
    "REMEASURE": ("Repeat measurement", "A repeat measurement is listed for clinician review."),
    "MEDICATION_REVIEW": ("Medication review", "A medication review is listed for follow-up."),
    "APPOINTMENT": ("Appointment follow-up", "An appointment-related follow-up is listed. Check with your care team for details."),
    "DEVICE_CHECK": ("Device check", "A device check is listed for follow-up."),
    "OTHER": ("General follow-up", "A general follow-up is listed. Check with your care team for details."),
}


def describe_demo_follow_up(row):
    if row["description"] == LEGACY_DEMO_FOLLOW_UP and row["followup_type"] in FOLLOW_UP_DETAILS:
        row["description"] = FOLLOW_UP_DETAILS[row["followup_type"]][1]
    return row


def _utc_time(value):
    return value.astimezone(timezone.utc).strftime("%b %d, %Y at %H:%M UTC")


def _describe_notification(row, *, clinician):
    kind = row["notification_type"]
    follow_up_type = row.pop("followup_type")
    follow_up_due = row.pop("followup_due")
    reading_name = row.pop("reading_name")
    reading_due = row.pop("reading_due")
    alert_vital = row.pop("alert_vital")
    severity = row.pop("alert_severity")

    if kind in {"FOLLOWUP_DUE", "FOLLOWUP_OVERDUE"} and follow_up_type in FOLLOW_UP_DETAILS:
        label, _ = FOLLOW_UP_DETAILS[follow_up_type]
        row["context"] = {"kind": "followup", "type": follow_up_type, "label": label, "at": follow_up_due}
        row["message"] = f"{label}. Due {_utc_time(follow_up_due)}." if follow_up_due else f"{label} is listed for follow-up."
    elif kind in {"UPCOMING_READING", "READING_OVERDUE", "MISSED_READING_ESCALATION"} and reading_name and reading_due:
        context = {"kind": "reading", "label": reading_name, "at": reading_due}
        if kind == "UPCOMING_READING" and row["message"] not in {
            "Please complete your next scheduled reading.",
            f"{reading_name} is scheduled.",
        }:
            context["original_message"] = row["message"]
        row["context"] = context
        row["message"] = f"A {reading_name} reading was scheduled for {_utc_time(reading_due)}."
    elif kind == "CLINICAL_ALERT" and alert_vital:
        if clinician:
            row["message"] = f"{severity.capitalize()} clinical alert for {alert_vital}." if severity else f"Clinical alert for {alert_vital}."
        else:
            row["message"] = f"A clinical alert for {alert_vital} is available for review by your care team."
    return row


def fetch_patient_notifications(cur, patient_id, limit, *, unread_only=False, offset=0, include_patient_id=False):
    return fetch_notifications(
        cur, patient_id, limit, unread_only=unread_only, offset=offset, include_patient_id=include_patient_id,
    )


def fetch_notifications(cur, recipient_id, limit, *, clinician=False, unread_only=False, offset=0, include_patient_id=False):
    recipient = "recipient_clinician_id" if clinician else "recipient_patient_id"
    patient_name = "p_patient.first_name || ' ' || p_patient.last_name" if clinician else "NULL"
    cur.execute(f"""
        WITH delivered AS MATERIALIZED (
            SELECT notification_id, patient_id, notification_type, priority, title, message,
                   status, created_at, sent_at, read_at, followup_id, occurrence_id, alert_id
            FROM public.notification
            WHERE {recipient} = %s AND status IN ('SENT', 'READ')
              AND (NOT %s OR status = 'SENT')
            ORDER BY sent_at DESC NULLS LAST, notification_id DESC
            LIMIT %s OFFSET %s
        )
        SELECT n.notification_id, n.patient_id, n.notification_type, n.priority, n.title, n.message,
               n.status, n.created_at, n.sent_at, n.read_at,
               f.followup_type, f.due_at AS followup_due,
               reading_type.vital_name AS reading_name, o.due_at AS reading_due,
               alert_type.vital_name AS alert_vital, a.severity AS alert_severity,
               {patient_name} AS patient_name
        FROM delivered n
        LEFT JOIN public.patient p_patient ON p_patient.patient_id = n.patient_id
        LEFT JOIN public.follow_up f ON f.followup_id = n.followup_id AND f.patient_id = n.patient_id
        LEFT JOIN public.scheduled_reading_occurrence o ON o.occurrence_id = n.occurrence_id
        LEFT JOIN public.monitoring_schedule s ON s.schedule_id = o.schedule_id
        LEFT JOIN public.monitoring_plan p ON p.plan_id = s.plan_id AND p.patient_id = n.patient_id
        LEFT JOIN public.vital_type reading_type ON reading_type.vital_type_id = s.vital_type_id
            AND p.patient_id IS NOT NULL
        LEFT JOIN public.alert a ON a.alert_id = n.alert_id AND a.patient_id = n.patient_id
        LEFT JOIN public.vital_type alert_type ON alert_type.vital_type_id = a.vital_type_id
        ORDER BY n.sent_at DESC NULLS LAST, n.notification_id DESC
    """, (recipient_id, unread_only, limit, offset))
    rows = cur.fetchall()
    for row in rows:
        if not clinician:
            row.pop("patient_name")
            if not include_patient_id:
                row.pop("patient_id")
        _describe_notification(row, clinician=clinician)
    return rows
