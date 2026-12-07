from datetime import datetime, timezone
from backend.services.worker_db import worker_connection


def create_followup_notifications(batch_size: int = 500) -> int:
    """Create patient + clinician reminders for due/overdue OPEN follow-ups."""
    inserted = 0
    with worker_connection() as (_, cur):
        cur.execute(
            """SELECT f.followup_id, f.patient_id, f.clinician_id, f.due_at,
                      p.first_name || ' ' || p.last_name AS patient_name
               FROM follow_up f JOIN patient p ON p.patient_id=f.patient_id
               WHERE f.status='OPEN' AND f.due_at <= now() + interval '24 hours'
                 AND NOT EXISTS (SELECT 1 FROM notification n WHERE n.followup_id=f.followup_id
                                 AND n.notification_type = CASE WHEN f.due_at < now()
                                     THEN 'FOLLOWUP_OVERDUE' ELSE 'FOLLOWUP_DUE' END)
               ORDER BY f.due_at LIMIT %s""", (batch_size,)
        )
        followups = cur.fetchall()
        for item in followups:
            overdue = item['due_at'] < datetime.now(timezone.utc)
            kind = 'FOLLOWUP_OVERDUE' if overdue else 'FOLLOWUP_DUE'
            priority = 'HIGH' if overdue else 'NORMAL'
            title = 'Overdue follow-up' if overdue else 'Follow-up due soon'
            message = f"{item['patient_name']}: {item['followup_id']} — follow-up is {'overdue' if overdue else 'due within 24 hours'}."
            for recipient_patient, recipient_clinician in ((item['patient_id'], None), (None, item['clinician_id'])):
                cur.execute(
                    """INSERT INTO notification(patient_id, recipient_patient_id, recipient_clinician_id,
                               notification_type, priority, title, message, followup_id)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (item['patient_id'], recipient_patient, recipient_clinician, kind, priority, title, message, item['followup_id'])
                )
                inserted += cur.rowcount
    return inserted


def escalate_unacknowledged_critical_alerts(batch_size: int = 250) -> int:
    """Notify the clinician about overdue CRITICAL NEW alerts without auto-acknowledging them."""
    changed = 0
    with worker_connection() as (_, cur):
        cur.execute(
            """SELECT a.alert_id, a.patient_id, a.clinician_id, a.triggered_at, r.escalation_delay_minutes
               FROM alert a JOIN alert_rule r ON r.rule_id=a.primary_rule_id
               WHERE a.severity='CRITICAL' AND a.status='NEW'
                 AND r.escalation_delay_minutes IS NOT NULL
                 AND a.triggered_at + make_interval(mins => r.escalation_delay_minutes) <= now()
                 AND NOT EXISTS (SELECT 1 FROM notification n
                                 WHERE n.alert_id=a.alert_id AND n.notification_type='ALERT_ESCALATION'
                                   AND n.recipient_clinician_id=a.clinician_id)
               ORDER BY a.triggered_at LIMIT %s FOR UPDATE OF a SKIP LOCKED""", (batch_size,)
        )
        alerts = cur.fetchall()
        for alert in alerts:
            cur.execute(
                """INSERT INTO notification(patient_id, recipient_clinician_id, notification_type,
                           priority, title, message, alert_id)
                   VALUES (%s,%s,'ALERT_ESCALATION','URGENT','Critical alert requires attention',
                           %s,%s) ON CONFLICT DO NOTHING""",
                (alert['patient_id'], alert['clinician_id'],
                 f"Critical alert #{alert['alert_id']} was automatically escalated.", alert['alert_id'])
            )
            changed += cur.rowcount
    return changed



def count_pending_notifications() -> int:
    """Count notifications still waiting to be published to the in-app inbox."""
    with worker_connection() as (_, cur):
        cur.execute(
            "SELECT COUNT(*) AS pending_count "
            "FROM notification WHERE status = 'PENDING'"
        )
        return cur.fetchone()["pending_count"]

def dispatch_pending_notifications(batch_size: int = 1000) -> int:
    """Publish pending notifications to the in-app inbox."""
    with worker_connection() as (_, cur):
        cur.execute(
            """WITH batch AS (
                 SELECT notification_id
                 FROM notification
                 WHERE status = 'PENDING'
                 ORDER BY created_at, notification_id
                 LIMIT %s
                 FOR UPDATE SKIP LOCKED
               )
               UPDATE notification n
               SET status = 'SENT', sent_at = now()
               FROM batch
               WHERE n.notification_id = batch.notification_id
               RETURNING n.notification_id""",
            (batch_size,)
        )
        return len(cur.fetchall())

def create_reading_overdue_notifications(batch_size: int = 500) -> dict:
    """Notify the patient after the grace deadline and clinician after escalation delay.

    Occurrence status is maintained by the occurrence worker.
    Notifications are generated only for missed occurrences.
    """
    patient_messages = 0
    clinician_messages = 0
    with worker_connection() as (_, cur):
        cur.execute("SELECT pg_advisory_xact_lock(72631, 2)")
        cur.execute(
            """SELECT o.occurrence_id, p.patient_id
               FROM scheduled_reading_occurrence o
               JOIN monitoring_schedule s ON s.schedule_id=o.schedule_id
               JOIN monitoring_plan mp ON mp.plan_id=s.plan_id
               JOIN patient p ON p.patient_id=mp.patient_id
               WHERE o.status = 'MISSED' AND o.grace_deadline_at <= now()
                 AND NOT EXISTS (SELECT 1 FROM notification n
                                 WHERE n.occurrence_id=o.occurrence_id
                                   AND n.notification_type='READING_OVERDUE'
                                   AND n.recipient_patient_id=p.patient_id)
               ORDER BY o.grace_deadline_at LIMIT %s""", (batch_size,)
        )
        overdue = cur.fetchall()
        for item in overdue:
            cur.execute(
                """INSERT INTO notification(patient_id, recipient_patient_id, notification_type,
                           priority, title, message, occurrence_id)
                   VALUES (%s,%s,'READING_OVERDUE','HIGH','Scheduled reading overdue',
                           'A scheduled reading is past its grace deadline.',%s)
                   ON CONFLICT DO NOTHING""",
                (item['patient_id'], item['patient_id'], item['occurrence_id'])
            )
            patient_messages += cur.rowcount

        cur.execute(
            """SELECT o.occurrence_id, p.patient_id, p.clinician_id
               FROM scheduled_reading_occurrence o
               JOIN monitoring_schedule s ON s.schedule_id=o.schedule_id
               JOIN monitoring_plan mp ON mp.plan_id=s.plan_id
               JOIN patient p ON p.patient_id=mp.patient_id
               WHERE o.status = 'MISSED'
                AND (
                    CASE
                        WHEN o.expected_source IS NULL
                            THEN s.escalation_delay_minutes
                        ELSE o.escalation_delay_minutes
                    END
                ) IS NOT NULL
                AND o.grace_deadline_at + make_interval(
                    mins => CASE
                        WHEN o.expected_source IS NULL
                            THEN s.escalation_delay_minutes
                        ELSE o.escalation_delay_minutes
                    END
                ) <= now()
                 AND NOT EXISTS (SELECT 1 FROM notification n
                                 WHERE n.occurrence_id=o.occurrence_id
                                   AND n.notification_type='MISSED_READING_ESCALATION'
                                   AND n.recipient_clinician_id=p.clinician_id)
               ORDER BY o.grace_deadline_at LIMIT %s""", (batch_size,)
        )
        escalations = cur.fetchall()
        for item in escalations:
            cur.execute(
                """INSERT INTO notification(patient_id, recipient_clinician_id, notification_type,
                           priority, title, message, occurrence_id)
                   VALUES (%s,%s,'MISSED_READING_ESCALATION','HIGH','Missed reading escalation',
                           'A patient has not completed a scheduled reading within the escalation window.',%s)
                   ON CONFLICT DO NOTHING""",
                (item['patient_id'], item['clinician_id'], item['occurrence_id'])
            )
            clinician_messages += cur.rowcount
    return {'patient_overdue_notifications': patient_messages,
            'clinician_escalations': clinician_messages}
