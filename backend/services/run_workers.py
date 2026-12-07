
import json

from backend.services.alert_engine import evaluate_recent_readings
from backend.services.occurrence_worker import (
    generate_scheduled_occurrences,
    evaluate_scheduled_occurrences,
)
from backend.services.notification_worker import (
    create_followup_notifications,
    escalate_unacknowledged_critical_alerts,
    create_reading_overdue_notifications,
    count_pending_notifications,
    dispatch_pending_notifications,
)


def evaluate_all_readings(batch_size: int = 500) -> dict:
    """Evaluate all eligible readings in batches without a local checkpoint."""
    cursor = 0
    total_readings = 0
    total_alerts = 0
    total_evidence = 0

    while True:
        result = evaluate_recent_readings(
            after_reading_id=cursor,
            batch_size=batch_size,
        )

        count = result["readings_evaluated"]
        if count == 0:
            break

        total_readings += count
        total_alerts += result["alerts_created_or_refreshed"]
        total_evidence += result["evidence_rows_added"]
        cursor = result["last_reading_id"]

        if count < batch_size:
            break

    return {
        "readings_evaluated": total_readings,
        "alerts_created_or_refreshed": total_alerts,
        "evidence_rows_added": total_evidence,
        "last_reading_id": cursor,
    }


if __name__ == "__main__":
    result = {
        "occurrences_generated": generate_scheduled_occurrences(),
        "occurrence_evaluation": evaluate_scheduled_occurrences(),
        "rule_evaluator": evaluate_all_readings(),
        "followup_notifications_created": create_followup_notifications(),
        "reading_notifications": create_reading_overdue_notifications(),
        "critical_alerts_escalated": escalate_unacknowledged_critical_alerts(),
        "notifications_dispatched": dispatch_pending_notifications(),
        "notifications_pending_delivery": count_pending_notifications(),
    }

    print(json.dumps(result, default=str, indent=2))
