"""Exercise the audit on the retained local PostgreSQL 18.7 fixture."""

import json
import subprocess
from datetime import timedelta
from pathlib import Path

from psycopg.types.json import Jsonb

from run_dashboard_trends_integration import DATABASE, ROOT, add_patient, fixture_connection, scalar

AUDIT = ROOT / "database/audits/synthetic_alert_review.sql"
MISSING = 9223372036854775807


def read_audit(db, alert_ids=(), *, include_simulation=True, use_transaction=True):
    """Resolve the psql inputs for assertions on individual result sets."""
    source = AUDIT.read_text()
    before, lookup = source.split("SELECT EXISTS (", 1)
    _, after = lookup.split(r"\gset", 1)
    body = "\n".join(line for line in (before + after).splitlines() if not line.startswith("\\"))
    origin_query = ("SELECT reading_id FROM simulation.reading_origin" if include_simulation
                    else "SELECT NULL::bigint AS reading_id WHERE false")
    ids = ",".join(str(int(alert_id)) for alert_id in alert_ids)
    body = body.replace(":'alert_ids'", f"'{ids}'")
    body = body.replace(":'include_simulation'", "'true'" if include_simulation else "'false'")
    body = body.replace(":read_origin_sql", origin_query)
    if not use_transaction:
        body = "\n".join(line for line in body.splitlines()
                         if not line.startswith(("BEGIN TRANSACTION", "SET TRANSACTION", "ROLLBACK;")))
    with db.cursor() as cur:
        cur.execute(body, prepare=False)
        rows = []
        while True:
            if cur.description is not None:
                rows.extend(cur.fetchall())
            if not cur.nextset():
                return rows


def add_rule(db, plan, *, vital=3, rule_type="THRESHOLD", low=90, high=100,
             context=None, window=None):
    return scalar(db, """
        INSERT INTO public.alert_rule
            (plan_id,vital_type_id,rule_type,low_limit,high_limit,severity,
             rule_parameters,context_type,context_value,evaluation_window)
        VALUES (%s,%s,%s,%s,%s,'HIGH',%s,%s,%s,%s) RETURNING rule_id
    """, (plan, vital, rule_type, low, high, Jsonb({}),
          "ACTIVITY_STATE" if context else None, context, window))


def add_alert(db, patient, rule, timestamp, *, vital=3, seed=False):
    alert = scalar(db, """
        INSERT INTO public.alert
            (patient_id,vital_type_id,primary_rule_id,clinician_id,severity,triggered_at,last_triggered_at)
        VALUES (%s,%s,%s,34,'HIGH',%s,%s) RETURNING alert_id
    """, (patient, vital, rule, timestamp, timestamp))
    if seed:
        db.execute("""
            INSERT INTO public.alert_status_history
                (alert_id,previous_status,new_status,changed_at,changed_by_actor_type,changed_by_clinician_id,change_reason)
            VALUES (%s,'NEW','ACKNOWLEDGED',%s,'CLINICIAN',34,'Synthetic demo acknowledgement')
        """, (alert, timestamp + timedelta(minutes=1)))
    return alert


def add_evidence(db, case, value, **options):
    patient, alert, rule, timestamp, vital = case
    observed = options.get("observed", value)
    source_reading = scalar(db, """
        INSERT INTO public.vital_reading
            (patient_id,vital_type_id,numeric_value,source,recorded_at,received_at)
        VALUES (%s,%s,%s,'MANUAL',%s,%s) RETURNING reading_id
    """, (patient, vital, value, timestamp, timestamp))
    details = {"source_reading_id": source_reading, **options.get("details", {})}
    evidence = scalar(db, """
        INSERT INTO public.alert_evidence
            (alert_id,reading_id,rule_id,evidence_type,observed_value,baseline_value,deviation_value,evidence_details,evaluated_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING evidence_id
    """, (alert, source_reading, rule, options.get("kind", "THRESHOLD"), observed,
          options.get("baseline"), options.get("deviation"), Jsonb(details), timestamp))
    return evidence, source_reading


def check_existing_database(db):
    assert scalar(db, "SELECT current_database()") == DATABASE and db.info.server_version == 180007
    rows = read_audit(db, [MISSING])
    scope = next(row["report"] for row in rows if row["section"] == "SCOPE")
    assert scope["read_only"] == "on" and scope["simulator_provenance_available"] is True
    assert any(row["section"] == "ALERT" and row["alert_id"] == MISSING
               and row["proposed_action"] == "NOT_FOUND" for row in rows)
    assert scalar(db, "SELECT current_setting('transaction_read_only')") == "off"

    # Run the unmodified SQL file through psql to cover optional-variable
    # handling and the actual read-only transaction on the retained fixture.
    docker_socket = Path.home() / ".docker" / "run" / "docker.sock"
    if not docker_socket.is_socket():
        docker_socket = Path("/var/run/docker.sock")
    output = subprocess.check_output(
        ["docker", "--host", f"unix://{docker_socket}", "exec", "-i", DATABASE,
         "psql", "-X", "-qAt", "-U", "postgres", "-d", DATABASE, "-f", "-"],
        input=AUDIT.read_text(), text=True,
    )
    scope_row = next(line for line in output.splitlines() if line.startswith("SCOPE|"))
    assert json.loads(scope_row.split("|", 3)[3])["read_only"] == "on"
    assert "UNLINKED_NOTIFICATION_SUMMARY|" in output
    print("PASS psql default invocation, read-only transaction, missing ID and rollback")


def check_classifications(db):
    with db.transaction(force_rollback=True):
        timestamp = scalar(db, "SELECT now() - interval '1 day'")
        patient = add_patient(db, 34, "Audit fixture")
        plan = scalar(db, """
            INSERT INTO public.monitoring_plan (patient_id,clinician_id,plan_name,start_date)
            VALUES (%s,34,'Audit fixture',CURRENT_DATE-5) RETURNING plan_id
        """, (patient,))
        labels = {}

        def case(label, *, vital=3, seed=False, **rule_options):
            rule = add_rule(db, plan, vital=vital, **rule_options)
            alert = add_alert(db, patient, rule, timestamp, vital=vital, seed=seed)
            labels[label] = alert
            return patient, alert, rule, timestamp, vital

        seed = case("seed unsupported", seed=True, low=99.5)
        add_evidence(db, seed, 99, details={"demo": True})
        partial = case("partial", seed=True)
        add_evidence(db, partial, 89, details={"demo": True})
        add_evidence(db, partial, 98, details={"demo": True})
        threshold = case("captured threshold", low=88)
        add_evidence(db, threshold, 89, details={"demo": True, "component": None, "low_limit": "90", "high_limit": None})
        unknown = case("current only")
        add_evidence(db, unknown, 98, details={"demo": True})
        case("seed without evidence", seed=True)
        context = case("context changed", vital=2, context="RESTING")
        add_evidence(db, context, 89, details={"demo": True, "component": None, "low_limit": "90", "high_limit": None})
        trend = case("captured trend", rule_type="TREND_CONSECUTIVE")
        add_evidence(db, trend, 96, kind="TREND", details={
            "demo": True, "direction": "ABOVE", "threshold": "95", "count": 2, "values": ["96", "97"],
        })
        persistence = case("captured persistence", rule_type="PERSISTENCE", window=timedelta(hours=2))
        add_evidence(db, persistence, 96, kind="PERSISTENCE", details={
            "demo": True, "direction": "ABOVE", "threshold": "95", "count": 2, "values": ["96", "94"],
        })
        malformed = case("malformed", rule_type="TREND_CONSECUTIVE")
        add_evidence(db, malformed, 96, kind="TREND", details={
            "demo": True, "direction": "ABOVE", "threshold": "95", "count": "lots", "values": {},
        })
        baseline = case("captured baseline", rule_type="BASELINE_DEVIATION", window=timedelta(days=7))
        add_evidence(db, baseline, 99, kind="BASELINE", baseline=90, deviation=9, details={
            "demo": True, "direction": "ABOVE", "deviation_percent": "10", "required_percent": "8",
        })
        invalid_baseline = case("inconsistent baseline", rule_type="BASELINE_DEVIATION", window=timedelta(days=7))
        add_evidence(db, invalid_baseline, 99, kind="BASELINE", baseline=90, deviation=9, details={
            "demo": True, "direction": "ABOVE", "deviation_percent": "70", "required_percent": "8",
        })
        unmarked = case("unmarked")
        add_evidence(db, unmarked, 99)
        simulated = case("simulated")
        evidence_id, reading_id = add_evidence(
            db, simulated, 89, details={"component": None, "low_limit": "90", "high_limit": None},
        )
        schedule = scalar(db, """
            INSERT INTO public.monitoring_schedule
                (plan_id,vital_type_id,frequency_type,scheduled_time,expected_source)
            VALUES (%s,3,'DAILY','08:00','MANUAL') RETURNING schedule_id
        """, (plan,))
        db.execute("""INSERT INTO simulation.reading_origin
            (schedule_id,due_at,reading_id,transaction_id,actionable)
            VALUES (%s,%s,%s,pg_current_xact_id(),true)
        """, (schedule, timestamp, reading_id))

        review = scalar(db, """
            INSERT INTO public.clinical_review(alert_id,clinician_id,reviewed_at,review_outcome,review_summary)
            VALUES (%s,34,now(),'CONTINUE_MONITORING','Authored fixture') RETURNING review_id
        """, (seed[1],))
        note = scalar(db, """
            INSERT INTO public.clinical_note(patient_id,clinician_id,review_id,note_type,note_text)
            VALUES (%s,34,%s,'GENERAL','Authored fixture') RETURNING note_id
        """, (patient, review))
        follow_up = scalar(db, """
            INSERT INTO public.follow_up(patient_id,clinician_id,review_id,followup_type,description,due_at)
            VALUES (%s,34,%s,'OTHER','Authored fixture',now()+interval '1 day') RETURNING followup_id
        """, (patient, review))
        linked = scalar(db, """
            INSERT INTO public.notification
                (patient_id,recipient_patient_id,notification_type,title,message,followup_id)
            VALUES (%s,%s,'FOLLOWUP_DUE','Fixture','Linked fixture',%s) RETURNING notification_id
        """, (patient, patient, follow_up))
        for _ in range(2):
            db.execute("""
                INSERT INTO public.notification
                    (patient_id,recipient_patient_id,notification_type,priority,title,message)
                VALUES (%s,%s,'UPCOMING_READING','LOW','Upcoming reading reminder','Please complete your next scheduled reading.')
            """, (patient, patient))

        rows = read_audit(db, use_transaction=False)
        alerts = {row["alert_id"]: row for row in rows if row["section"] == "ALERT"}
        expected = {
            "seed unsupported": "FULLY_UNSUPPORTED", "partial": "PARTIALLY_SUPPORTED",
            "captured threshold": "VALID", "current only": "MANUAL_REVIEW",
            "seed without evidence": "MANUAL_REVIEW", "context changed": "MANUAL_REVIEW",
            "captured trend": "VALID", "captured persistence": "FULLY_UNSUPPORTED",
            "malformed": "MANUAL_REVIEW", "captured baseline": "VALID",
            "inconsistent baseline": "MANUAL_REVIEW", "simulated": "VALID",
        }
        assert {label: alerts[labels[label]]["report"]["classification"] for label in expected} == expected
        assert labels["unmarked"] not in alerts
        details = [row["report"] for row in rows if row["section"] == "EVIDENCE"]
        demo = next(row for row in details if row["rule_id"] == seed[2])
        assert demo["current_threshold_finding"] == "MATCHES_CURRENT_RULE" and demo["limits_differ_from_current"]
        assert demo["rule_basis"] == "RECONSTRUCTED_SEED_CONFIG" and demo["finding"] == "UNSUPPORTED"
        assert any(row["evidence_id"] == evidence_id and row["finding"] == "SUPPORTED" for row in details)
        report = alerts[seed[1]]["report"]
        assert report["review_ids"] == [review] and report["note_ids"] == [note]
        assert report["follow_up_ids"] == [follow_up] and report["notification_ids"] == [linked]
        assert len(report["history_ids"]) == 2
        groups = [row["report"] for row in rows if row["section"] == "UNLINKED_NOTIFICATION_GROUP"]
        assert any(group["patient_id"] == patient and group["notification_count"] == 2
                   and group["pending"] == 2 and group["legacy_seed_signature"] for group in groups)
        assert all(linked not in group["notification_ids"] for group in groups)
        assert {row["report"]["summary_dimension"] for row in rows if row["section"] == "SUMMARY"} == {
            "ALL", "BY_SEVERITY", "BY_STATUS", "BY_VITAL", "BY_PATIENT", "BY_RULE_TYPE", "BY_SEVERITY_STATUS_VITAL_RULE",
        }
        fallback = read_audit(db, [simulated[1]], include_simulation=False, use_transaction=False)
        assert next(row["report"] for row in fallback if row["section"] == "ALERT")["classification"] == "MANUAL_REVIEW"
        assert scalar(db, "SELECT status FROM public.alert WHERE alert_id=%s", (seed[1],)) == "ACKNOWLEDGED"
        assert scalar(db, "SELECT note_text FROM public.clinical_note WHERE note_id=%s", (note,)) == "Authored fixture"
        print("PASS 12 classified cases, provenance fallback, summaries, linked records, and unlinked reminder grouping")


if __name__ == "__main__":
    with fixture_connection() as connection:
        check_existing_database(connection)
        check_classifications(connection)
