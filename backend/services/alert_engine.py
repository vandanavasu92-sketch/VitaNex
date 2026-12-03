import json
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from psycopg.types.json import Jsonb
from backend.services.worker_db import worker_connection


def _reading_value(row, component):
    if row['vital_type_id'] == 1:
        return Decimal(row['systolic'] if component == 'SYSTOLIC' else row['diastolic'])
    if row['numeric_value'] is None:
        return None
    return Decimal(row['numeric_value'])


def _outside(value, low, high):
    return (low is not None and value < Decimal(low)) or (high is not None and value > Decimal(high))


def _evaluate_rule(cur, reading, rule):
    if rule['context_type'] is not None:
        cur.execute(
            "SELECT 1 FROM reading_context WHERE reading_id=%s AND context_type=%s AND context_value=%s",
            (reading['reading_id'], rule['context_type'], rule['context_value']),
        )
        if cur.fetchone() is None:
            return None
    component = rule['measured_component']
    value = _reading_value(reading, component)
    if value is None:
        return None
    params = rule['rule_parameters'] or {}
    if not isinstance(params, dict):
        return None
    if rule['rule_type'] == 'THRESHOLD':
        if _outside(value, rule['low_limit'], rule['high_limit']):
            return (
                'THRESHOLD',
                value,
                None,
                {
                    'component': component,
                    'low_limit': (
                        str(rule['low_limit'])
                        if rule['low_limit'] is not None
                        else None
                    ),
                    'high_limit': (
                        str(rule['high_limit'])
                        if rule['high_limit'] is not None
                        else None
                    )
                }
            )
        return None

    direction = str(params.get('direction', 'ABOVE')).upper()
    if direction not in ('ABOVE', 'BELOW'):
        return None
    if rule['rule_type'] in ('TREND_CONSECUTIVE', 'PERSISTENCE'):
        threshold = Decimal(str(params.get('threshold', rule['high_limit'] or rule['low_limit'] or value)))
        comparator = (lambda v: v > threshold) if direction == 'ABOVE' else (lambda v: v < threshold)
        required = max(int(params.get('count', params.get('minimum_count', 3))), 1)
        cur.execute(
            """SELECT vr.numeric_value, bp.systolic, bp.diastolic
               FROM vital_reading vr LEFT JOIN blood_pressure_detail bp ON bp.reading_id=vr.reading_id
               WHERE vr.patient_id=%s AND vr.vital_type_id=%s AND vr.quality_status='VALID'
                 AND vr.recorded_at <= %s AND vr.recorded_at >= %s
               ORDER BY vr.recorded_at DESC LIMIT %s""",
            (reading['patient_id'], reading['vital_type_id'], reading['recorded_at'],
             reading['recorded_at'] - (rule['evaluation_window'] or timedelta(days=30)),
             required),
        )
        recent = cur.fetchall()
        values = [_reading_value(dict(r, vital_type_id=reading['vital_type_id']), component) for r in recent]
        if len(values) >= required and all(v is not None and comparator(v) for v in values[:required]):
            evidence_type = 'TREND' if rule['rule_type'] == 'TREND_CONSECUTIVE' else 'PERSISTENCE'
            return (evidence_type, value, None, {'direction': direction, 'threshold': str(threshold), 'count': required, 'values': [str(v) for v in values[:required]]})
        return None

    if rule['rule_type'] == 'BASELINE_DEVIATION':
        cur.execute(
            """SELECT AVG(CASE WHEN vr.vital_type_id=1
                         THEN CASE WHEN %s='SYSTOLIC' THEN bp.systolic ELSE bp.diastolic END
                         ELSE vr.numeric_value END) AS baseline
               FROM vital_reading vr LEFT JOIN blood_pressure_detail bp ON bp.reading_id=vr.reading_id
               WHERE vr.patient_id=%s AND vr.vital_type_id=%s AND vr.quality_status='VALID'
                 AND vr.recorded_at < %s AND vr.recorded_at >= %s""",
            (component, reading['patient_id'], reading['vital_type_id'], reading['recorded_at'],
             reading['recorded_at'] - rule['evaluation_window']),
        )
        baseline_row = cur.fetchone()
        baseline = baseline_row['baseline'] if baseline_row else None
        if baseline is None or Decimal(baseline) == 0:
            return None
        baseline = Decimal(baseline)
        deviation_pct = abs(value - baseline) / abs(baseline) * Decimal(100)
        limit_pct = Decimal(str(params.get('deviation_percent', 30)))
        if deviation_pct >= limit_pct and ((direction == 'ABOVE' and value > baseline) or (direction == 'BELOW' and value < baseline)):
            return ('BASELINE', value, baseline, {'direction': direction, 'deviation_percent': str(deviation_pct), 'required_percent': str(limit_pct), 'component': component})
    return None


def evaluate_recent_readings(after_reading_id: int = 0, batch_size: int = 500) -> dict:
    """Evaluate the next batch of VALID clinical readings after the saved cursor."""
    alerts_touched = 0
    added_evidence = 0
    with worker_connection() as (_, cur):
        cur.execute(
            """SELECT vr.reading_id, vr.patient_id, vr.vital_type_id, vr.numeric_value,
                      vr.recorded_at, vr.received_at, bp.systolic, bp.diastolic,
                      p.clinician_id
               FROM vital_reading vr JOIN patient p ON p.patient_id=vr.patient_id
               LEFT JOIN blood_pressure_detail bp ON bp.reading_id=vr.reading_id
               WHERE vr.quality_status='VALID' AND vr.vital_type_id BETWEEN 1 AND 7
                 AND vr.reading_id > %s
               ORDER BY vr.reading_id LIMIT %s""", (after_reading_id, batch_size)
        )
        readings = cur.fetchall()
        last_reading_id = readings[-1]['reading_id'] if readings else after_reading_id
        for reading in readings:
            cur.execute(
                """SELECT r.* FROM alert_rule r JOIN monitoring_plan mp ON mp.plan_id=r.plan_id
                   WHERE mp.patient_id=%s AND mp.status='ACTIVE' AND r.vital_type_id=%s AND r.enabled
                   ORDER BY r.rule_id""", (reading['patient_id'], reading['vital_type_id'])
            )
            rules = cur.fetchall()
            for rule in rules:
                result = _evaluate_rule(cur, reading, rule)
                if result is None:
                    continue
                evidence_type, observed, baseline, details = result
                cur.execute(
                    """INSERT INTO alert(patient_id, vital_type_id, primary_rule_id, clinician_id,
                                          severity, status, triggered_at, last_triggered_at)
                       VALUES (%s,%s,%s,%s,%s,'NEW',%s,%s)
                       ON CONFLICT (patient_id, primary_rule_id) WHERE status <> 'RESOLVED'
                       DO UPDATE SET last_triggered_at=GREATEST(alert.last_triggered_at, EXCLUDED.last_triggered_at)
                       RETURNING alert_id""",
                    (reading['patient_id'], reading['vital_type_id'], rule['rule_id'], reading['clinician_id'],
                     rule['severity'], reading['recorded_at'], reading['recorded_at'])
                )
                alert_id = cur.fetchone()['alert_id']
                alerts_touched += 1
                priority = 'URGENT' if rule['severity'] == 'CRITICAL' else ('HIGH' if rule['severity'] == 'HIGH' else 'NORMAL')
                for recipient_patient, recipient_clinician in ((reading['patient_id'], None), (None, reading['clinician_id'])):
                    cur.execute(
                        """INSERT INTO notification(patient_id, recipient_patient_id, recipient_clinician_id,
                                   notification_type, priority, title, message, alert_id)
                           VALUES (%s,%s,%s,'CLINICAL_ALERT',%s,'Clinical alert triggered',
                                   'A monitored vital reading matched an active clinical rule.',%s)
                           ON CONFLICT DO NOTHING""",
                        (reading['patient_id'], recipient_patient, recipient_clinician, priority, alert_id),
                    )
                cur.execute(
                    """INSERT INTO alert_evidence(alert_id, reading_id, rule_id, evidence_type,
                              observed_value, baseline_value, deviation_value, evidence_details, evaluated_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT DO NOTHING""",
                    (alert_id, reading['reading_id'],
                     rule['rule_id'], evidence_type, observed, baseline,
                     (observed - baseline) if baseline is not None else None,
                     Jsonb({**details, 'source_reading_id': reading['reading_id']}, dumps=lambda obj: json.dumps(obj, default=str)), datetime.now(timezone.utc))
                )
                if cur.rowcount:
                    added_evidence += 1
    return {'readings_evaluated': len(readings), 'last_reading_id': last_reading_id,
            'alerts_created_or_refreshed': alerts_touched, 'evidence_rows_added': added_evidence}
