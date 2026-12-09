-- Apply as the owner of the VitaNex application tables.
BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'vitanex_simulation') THEN
        CREATE ROLE vitanex_simulation NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    IF EXISTS (
        SELECT FROM pg_catalog.pg_roles r WHERE r.rolname = 'vitanex_simulation'
        AND (r.rolcanlogin OR r.rolsuper OR r.rolbypassrls OR r.rolcreatedb
             OR r.rolcreaterole OR r.rolreplication OR EXISTS (
                 SELECT FROM pg_catalog.pg_auth_members m WHERE m.member = r.oid
             ))
    ) THEN
        RAISE EXCEPTION 'Existing simulation role is not restricted';
    END IF;
END
$$;

CREATE SCHEMA simulation;
REVOKE ALL ON SCHEMA simulation FROM PUBLIC;
GRANT USAGE ON SCHEMA simulation TO vitanex_simulation;
ALTER DEFAULT PRIVILEGES IN SCHEMA simulation REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

CREATE TABLE simulation.approved_patient (
    patient_id bigint PRIMARY KEY REFERENCES public.patient(patient_id)
);

CREATE TABLE simulation.execution_control (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    enabled boolean NOT NULL DEFAULT false
);
INSERT INTO simulation.execution_control DEFAULT VALUES;

-- Serialize operator changes with a batch. Change the control row version
-- on allowlist edits so a writer with an older snapshot cannot use it.
CREATE FUNCTION simulation.lock_policy_change()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(72631, 3);
    IF TG_TABLE_NAME = 'approved_patient' THEN
        UPDATE simulation.execution_control SET enabled = enabled WHERE singleton;
    END IF;
    RETURN NULL;
END
$$;

CREATE TRIGGER lock_approved_patient_change
BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ON simulation.approved_patient
FOR EACH STATEMENT EXECUTE FUNCTION simulation.lock_policy_change();

CREATE TRIGGER lock_execution_control_change
BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ON simulation.execution_control
FOR EACH STATEMENT EXECUTE FUNCTION simulation.lock_policy_change();

CREATE TABLE simulation.checkpoint (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    initial_end timestamptz,
    incremental_end timestamptz
);
INSERT INTO simulation.checkpoint DEFAULT VALUES;

-- A reading and its slot are inserted in the same transaction. Only the
-- current transaction may publish alerts for its own actionable readings.
CREATE TABLE simulation.reading_origin (
    schedule_id bigint NOT NULL REFERENCES public.monitoring_schedule(schedule_id),
    due_at timestamptz NOT NULL,
    reading_id bigint NOT NULL UNIQUE REFERENCES public.vital_reading(reading_id),
    transaction_id xid8 NOT NULL,
    actionable boolean NOT NULL,
    PRIMARY KEY (schedule_id, due_at)
);

CREATE VIEW simulation.approved_scope WITH (security_barrier = true) AS
SELECT p.patient_id
FROM simulation.approved_patient a
JOIN public.patient p USING (patient_id)
WHERE p.patient_id = 274 OR p.clinician_id = 34;

CREATE FUNCTION simulation.in_scope(target_patient bigint)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT EXISTS (
        SELECT FROM simulation.approved_scope p WHERE p.patient_id = target_patient
    )
$$;

CREATE VIEW simulation.eligible_schedule WITH (security_barrier = true) AS
SELECT s.*, p.patient_id, p.start_date AS plan_start_date,
       p.end_date AS plan_end_date, d.device_type, d.current_status
FROM public.monitoring_schedule s
JOIN public.monitoring_plan p USING (plan_id)
JOIN simulation.approved_scope pt USING (patient_id)
LEFT JOIN public.device d ON d.device_id = s.device_id AND d.patient_id = p.patient_id
WHERE s.schedule_status = 'ACTIVE' AND p.status = 'ACTIVE'
  AND p.start_date <= (statement_timestamp() AT TIME ZONE 'UTC')::date
  AND (p.end_date IS NULL OR p.end_date >= (statement_timestamp() AT TIME ZONE 'UTC')::date);

CREATE FUNCTION simulation.eligible_slot(
    target_schedule bigint, due timestamptz, template boolean
)
RETURNS SETOF simulation.eligible_schedule
LANGUAGE sql STABLE
SET search_path = pg_catalog, pg_temp
SET TimeZone = 'UTC'
AS $$
    SELECT s.*
    FROM simulation.eligible_schedule s
    WHERE s.schedule_id = target_schedule
      AND due >= statement_timestamp() - interval '7 days 5 minutes'
      AND due <= statement_timestamp()
      AND (template OR due >= s.effective_from)
      AND (due AT TIME ZONE 'UTC')::date >= s.plan_start_date
      AND (s.plan_end_date IS NULL OR (due AT TIME ZONE 'UTC')::date <= s.plan_end_date)
      AND CASE s.frequency_type
          WHEN 'INTERVAL' THEN
              mod(extract(epoch FROM ((due AT TIME ZONE 'UTC') - s.plan_start_date::timestamp)),
                  s.interval_minutes::numeric * 60) = 0
          WHEN 'DAILY' THEN (due AT TIME ZONE 'UTC')::time = s.scheduled_time
          WHEN 'SPECIFIC_DAYS' THEN
              (due AT TIME ZONE 'UTC')::time = s.scheduled_time
              AND extract(isodow FROM due AT TIME ZONE 'UTC') = ANY(s.days_of_week)
      END
$$;

CREATE FUNCTION simulation.device_eligible(s simulation.eligible_schedule)
RETURNS boolean
LANGUAGE sql IMMUTABLE
SET search_path = pg_catalog, pg_temp
AS $$
    -- Mirrors common/device_compatibility.py. Degraded battery can still measure.
    SELECT s.expected_source = 'MANUAL' OR coalesce(
        s.current_status IN ('CONNECTED', 'LOW_BATTERY') AND
        CASE s.vital_type_id
            WHEN 1 THEN s.device_type = 'BP_MONITOR'
            WHEN 2 THEN s.device_type = 'SMARTWATCH'
            WHEN 3 THEN s.device_type IN ('PULSE_OXIMETER', 'SMARTWATCH')
            WHEN 4 THEN s.device_type IN ('GLUCOSE_METER', 'CGM')
            WHEN 5 THEN s.device_type = 'THERMOMETER'
            WHEN 6 THEN s.device_type = 'SMART_SCALE'
            WHEN 7 THEN s.device_type = 'RESPIRATORY_MONITOR'
            WHEN 8 THEN s.device_type IN ('FITNESS_TRACKER', 'SMARTWATCH')
            WHEN 9 THEN s.device_type IN ('SLEEP_TRACKER', 'SMARTWATCH')
        END, false)
$$;

CREATE FUNCTION simulation.slot_status(s simulation.eligible_schedule, due timestamptz)
RETURNS text
LANGUAGE sql STABLE
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT CASE
        WHEN EXISTS (SELECT FROM simulation.reading_origin o
                     WHERE o.schedule_id = s.schedule_id AND o.due_at = due)
            THEN 'duplicate'
        WHEN NOT simulation.device_eligible(s) THEN 'device_skipped'
        WHEN EXISTS (
            SELECT FROM public.vital_reading r
            WHERE r.patient_id = s.patient_id AND r.vital_type_id = s.vital_type_id
              AND r.quality_status = 'VALID'
              AND r.recorded_at BETWEEN due AND due + make_interval(mins => s.grace_period_minutes)
              AND (s.frequency_type <> 'INTERVAL'
                   OR r.recorded_at < due + make_interval(mins => s.interval_minutes))
              AND r.received_at <= statement_timestamp()
              AND r.source = s.expected_source
              AND r.device_id IS NOT DISTINCT FROM s.device_id
              AND NOT EXISTS (
                  SELECT FROM public.scheduled_reading_occurrence o
                  WHERE o.matched_reading_id = r.reading_id
                    AND (o.schedule_id, o.due_at) <> (s.schedule_id, due)
              )
        ) THEN 'existing'
        ELSE 'proposed'
    END
$$;

CREATE FUNCTION simulation.plan_slots(slots jsonb, template boolean)
RETURNS TABLE (schedule_id bigint, due_at timestamptz, status text, occurrence_exists boolean)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
SET TimeZone = 'UTC'
AS $$
    SELECT s.schedule_id, slot.due_at, simulation.slot_status(s, slot.due_at),
           EXISTS (SELECT FROM public.scheduled_reading_occurrence o
                   WHERE o.schedule_id = s.schedule_id AND o.due_at = slot.due_at
                     AND o.status <> 'CANCELLED')
    FROM jsonb_to_recordset(slots) AS slot(schedule_id bigint, due_at timestamptz)
    CROSS JOIN LATERAL simulation.eligible_slot(slot.schedule_id, slot.due_at, template) s
$$;

CREATE FUNCTION simulation.lock_writes()
RETURNS void
LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    may_write boolean;
BEGIN
    PERFORM pg_advisory_xact_lock(72631, 3);
    SELECT enabled INTO may_write
    FROM simulation.execution_control WHERE singleton
    FOR SHARE;
    IF may_write IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'Simulation database writes are disabled' USING ERRCODE = '55000';
    END IF;
    PERFORM pg_advisory_xact_lock(72631, 2);
END;
$$;

CREATE FUNCTION simulation.insert_reading(
    target_schedule bigint, due timestamptz, initial boolean, payload jsonb
)
RETURNS TABLE (status text, reading_id bigint)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
SET TimeZone = 'UTC'
AS $$
DECLARE
    s simulation.eligible_schedule;
    result text;
    new_reading bigint;
BEGIN
    PERFORM simulation.lock_writes();
    IF initial IS NULL OR (initial AND EXISTS (
        SELECT FROM simulation.checkpoint c WHERE c.initial_end IS NOT NULL
    )) THEN
        RAISE EXCEPTION 'Initial refresh is unavailable';
    END IF;
    SELECT * INTO STRICT s FROM simulation.eligible_slot(target_schedule, due, initial);
    IF NOT initial AND due < statement_timestamp() - interval '48 hours 5 minutes' THEN
        RAISE EXCEPTION 'Incremental slot is outside the supported window';
    END IF;

    -- Serialize with concurrent device status and patient assignment updates.
    PERFORM FROM public.patient p WHERE p.patient_id = s.patient_id FOR SHARE;
    IF s.expected_source = 'DEVICE' THEN
        PERFORM FROM public.device d WHERE d.device_id = s.device_id FOR SHARE;
    END IF;
    SELECT * INTO STRICT s FROM simulation.eligible_slot(target_schedule, due, initial);
    result := simulation.slot_status(s, due);
    IF result <> 'proposed' THEN
        RETURN QUERY SELECT result, NULL::bigint;
        RETURN;
    END IF;

    -- Deferred detail triggers run as the transaction role at commit. Drain
    -- their queues under the definer after all dependent rows are present.
    SET CONSTRAINTS
        public.ct_blood_pressure_reading, public.ct_blood_pressure_detail,
        public.ct_steps_reading, public.ct_steps_detail,
        public.ct_sleep_reading, public.ct_sleep_detail DEFERRED;
    INSERT INTO public.vital_reading AS r
        (patient_id, vital_type_id, device_id, numeric_value, original_unit, recorded_at, received_at, source)
    SELECT s.patient_id, s.vital_type_id, s.device_id, (payload->>'numeric_value')::numeric,
           CASE WHEN s.vital_type_id IN (4, 5, 6) THEN v.canonical_unit END,
           due, clock_timestamp(), s.expected_source
    FROM public.vital_type v WHERE v.vital_type_id = s.vital_type_id
    RETURNING r.reading_id INTO STRICT new_reading;

    CASE s.vital_type_id
        WHEN 1 THEN
            INSERT INTO public.blood_pressure_detail (reading_id, systolic, diastolic)
            VALUES (new_reading, (payload->>'systolic')::smallint, (payload->>'diastolic')::smallint);
        WHEN 8 THEN
            INSERT INTO public.step_aggregate
                (reading_id, activity_date, total_steps, completeness_status, activity_type)
            VALUES (new_reading, (due AT TIME ZONE 'UTC')::date,
                    (payload->>'total_steps')::integer, payload->>'completeness_status',
                    payload->>'activity_type');
        WHEN 9 THEN
            INSERT INTO public.sleep_session (reading_id, sleep_start, sleep_end, session_type)
            VALUES (new_reading, (payload->>'sleep_start')::timestamptz, due, payload->>'session_type');
        ELSE NULL;
    END CASE;
    INSERT INTO public.reading_context (reading_id, context_type, context_value)
    SELECT new_reading, key, value FROM jsonb_each_text(payload->'contexts');

    INSERT INTO simulation.reading_origin (schedule_id, due_at, reading_id, transaction_id, actionable)
    VALUES (s.schedule_id, due, new_reading, pg_current_xact_id(), NOT initial);
    SET CONSTRAINTS
        public.ct_blood_pressure_reading, public.ct_blood_pressure_detail,
        public.ct_steps_reading, public.ct_steps_detail,
        public.ct_sleep_reading, public.ct_sleep_detail IMMEDIATE;
    RETURN QUERY SELECT 'inserted'::text, new_reading;
END
$$;

-- The evaluator uses the same clinical rule code and may read eligible
-- patients' historical values as context. It cannot write these base tables.
GRANT SELECT (reading_id, patient_id, vital_type_id, numeric_value, recorded_at, quality_status)
ON public.vital_reading TO vitanex_simulation;
GRANT SELECT (reading_id, systolic, diastolic)
ON public.blood_pressure_detail TO vitanex_simulation;
GRANT SELECT (reading_id, context_type, context_value)
ON public.reading_context TO vitanex_simulation;

CREATE POLICY simulation_reading_select ON public.vital_reading
FOR SELECT TO vitanex_simulation USING (simulation.in_scope(patient_id));
CREATE POLICY simulation_pressure_select ON public.blood_pressure_detail
FOR SELECT TO vitanex_simulation USING (
    EXISTS (SELECT FROM public.vital_reading r WHERE r.reading_id = blood_pressure_detail.reading_id)
);
CREATE POLICY simulation_context_select ON public.reading_context
FOR SELECT TO vitanex_simulation USING (
    EXISTS (SELECT FROM public.vital_reading r WHERE r.reading_id = reading_context.reading_id)
);

CREATE VIEW simulation.eligible_rule WITH (security_barrier = true) AS
SELECT r.* FROM public.alert_rule r
WHERE r.enabled AND EXISTS (
    SELECT FROM simulation.eligible_schedule s WHERE s.plan_id = r.plan_id
      AND s.vital_type_id = r.vital_type_id
);

CREATE FUNCTION simulation.finish_batch(initial boolean, batch_end timestamptz)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    PERFORM simulation.lock_writes();
    IF initial IS NULL OR batch_end IS NULL
       OR batch_end > statement_timestamp() OR batch_end < statement_timestamp() - interval '5 minutes' THEN
        RAISE EXCEPTION 'Invalid simulation checkpoint';
    END IF;
    IF initial THEN
        UPDATE simulation.checkpoint
        SET initial_end = batch_end, incremental_end = coalesce(incremental_end, batch_end)
        WHERE initial_end IS NULL;
    ELSE
        UPDATE simulation.checkpoint SET incremental_end = batch_end
        WHERE incremental_end IS NULL OR incremental_end < batch_end;
    END IF;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Simulation checkpoint has already been advanced';
    END IF;
END
$$;

CREATE FUNCTION simulation.count_pending(window_start timestamptz, batch_end timestamptz)
RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
SET TimeZone = 'UTC'
AS $$
    SELECT count(*)
    FROM simulation.eligible_schedule s
    JOIN public.scheduled_reading_occurrence occ USING (schedule_id)
    WHERE window_start >= batch_end - interval '7 days' AND window_start < batch_end
      AND batch_end <= statement_timestamp()
      AND occ.status IN ('PENDING', 'MISSED')
      AND occ.due_at >= greatest(s.effective_from, batch_end - interval '7 days',
                                 s.plan_start_date::timestamp AT TIME ZONE 'UTC')
      AND occ.due_at < batch_end
      AND (occ.due_at >= window_start OR occ.grace_deadline_at >= window_start)
$$;

CREATE FUNCTION simulation.process_occurrences(
    slots jsonb, window_start timestamptz, batch_end timestamptz
)
RETURNS TABLE (created bigint, evaluated bigint, completed bigint, reconciled bigint, missed bigint)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
SET TimeZone = 'UTC'
AS $$
DECLARE
    o record;
    reading bigint;
    evaluated_at timestamptz;
BEGIN
    PERFORM simulation.lock_writes();
    IF slots IS NULL OR jsonb_array_length(slots) > 6000 OR window_start IS NULL OR batch_end IS NULL
       OR window_start < batch_end - interval '7 days' OR window_start >= batch_end
       OR batch_end > statement_timestamp() OR batch_end < statement_timestamp() - interval '5 minutes' THEN
        RAISE EXCEPTION 'Invalid occurrence window';
    END IF;
    PERFORM FROM public.patient p
    WHERE EXISTS (SELECT FROM simulation.eligible_schedule s WHERE s.patient_id = p.patient_id)
    ORDER BY p.patient_id FOR SHARE;
    evaluated_at := clock_timestamp();

    IF EXISTS (
        SELECT FROM jsonb_to_recordset(slots) AS slot(schedule_id bigint, due_at timestamptz)
        WHERE slot.due_at < window_start OR slot.due_at >= batch_end OR NOT EXISTS (
            SELECT FROM simulation.eligible_slot(slot.schedule_id, slot.due_at, false)
        )
    ) THEN
        RAISE EXCEPTION 'Invalid occurrence slot';
    END IF;

    INSERT INTO public.scheduled_reading_occurrence
        (schedule_id, due_at, grace_deadline_at, expected_source, expected_device_id, escalation_delay_minutes)
    SELECT s.schedule_id, slot.due_at, slot.due_at + make_interval(mins => s.grace_period_minutes),
           s.expected_source, s.device_id, s.escalation_delay_minutes
    FROM jsonb_to_recordset(slots) AS slot(schedule_id bigint, due_at timestamptz)
    JOIN simulation.eligible_schedule s USING (schedule_id)
    ON CONFLICT (schedule_id, due_at) WHERE status <> 'CANCELLED' DO NOTHING;
    GET DIAGNOSTICS created = ROW_COUNT;

    evaluated := 0;
    completed := 0;
    reconciled := 0;
    missed := 0;
    -- Include still-pending slots whose grace crossed the previous checkpoint.
    -- Preserve the existing worker's order across overlapping schedules.
    FOR o IN
        SELECT occ.*, s.patient_id, s.vital_type_id,
               s.expected_source AS schedule_source, s.device_id AS schedule_device
        FROM simulation.eligible_schedule s
        JOIN public.scheduled_reading_occurrence occ USING (schedule_id)
        WHERE occ.status IN ('PENDING', 'MISSED')
          AND occ.due_at >= greatest(s.effective_from, batch_end - interval '7 days',
                                     s.plan_start_date::timestamp AT TIME ZONE 'UTC')
          AND occ.due_at < batch_end
          AND (occ.due_at >= window_start OR occ.grace_deadline_at >= window_start)
        ORDER BY occ.due_at, occ.occurrence_id LIMIT 12001
    LOOP
        evaluated := evaluated + 1;
        IF evaluated > 12000 THEN
            RAISE EXCEPTION 'Occurrence evaluation limit exceeded';
        END IF;
        -- Preserve the worker's reconciliation semantics: late receipt is
        -- allowed, while the recorded timestamp must be in the grace window.
        SELECT r.reading_id INTO reading
        FROM public.vital_reading r
        WHERE r.patient_id = o.patient_id AND r.vital_type_id = o.vital_type_id
          AND r.quality_status = 'VALID'
          AND r.recorded_at BETWEEN o.due_at AND o.grace_deadline_at
          AND r.received_at <= evaluated_at
          AND r.source = coalesce(o.expected_source, o.schedule_source)
          AND r.device_id IS NOT DISTINCT FROM
              CASE WHEN o.expected_source IS NULL THEN o.schedule_device ELSE o.expected_device_id END
          AND NOT EXISTS (
              SELECT FROM public.scheduled_reading_occurrence matched
              WHERE matched.matched_reading_id = r.reading_id
          )
        ORDER BY r.recorded_at, r.reading_id
        LIMIT 1;

        IF reading IS NOT NULL THEN
            UPDATE public.scheduled_reading_occurrence
            SET status = 'COMPLETED', matched_reading_id = reading,
                completed_at = evaluated_at, last_evaluated_at = evaluated_at
            WHERE occurrence_id = o.occurrence_id;
            completed := completed + 1;
            IF o.status = 'MISSED' THEN
                reconciled := reconciled + 1;
            END IF;
        ELSIF o.status = 'PENDING' AND o.grace_deadline_at < evaluated_at THEN
            UPDATE public.scheduled_reading_occurrence
            SET status = 'MISSED', missed_at = evaluated_at, last_evaluated_at = evaluated_at
            WHERE occurrence_id = o.occurrence_id;
            missed := missed + 1;
        END IF;
    END LOOP;
    RETURN NEXT;
END
$$;

CREATE FUNCTION simulation.record_alert(
    target_reading bigint, target_rule bigint, evidence_kind text,
    observed numeric, baseline numeric, details jsonb
)
RETURNS TABLE (alerts bigint, evidence bigint, generated bigint, dispatched bigint)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
SET TimeZone = 'UTC'
AS $$
DECLARE
    event record;
    affected_alert bigint;
    new_notifications bigint[];
BEGIN
    PERFORM simulation.lock_writes();
    SELECT r.patient_id, r.vital_type_id, r.recorded_at, p.clinician_id, rule.severity
    INTO STRICT event
    FROM simulation.reading_origin origin
    JOIN public.vital_reading r USING (reading_id)
    JOIN public.patient p USING (patient_id)
    JOIN simulation.eligible_schedule s ON s.schedule_id = origin.schedule_id
    JOIN public.alert_rule rule ON rule.plan_id = s.plan_id AND rule.vital_type_id = r.vital_type_id
    WHERE origin.reading_id = target_reading AND origin.transaction_id = pg_current_xact_id()
      AND origin.actionable AND r.quality_status = 'VALID'
      AND r.recorded_at >= statement_timestamp() - interval '24 hours 5 minutes'
      AND rule.rule_id = target_rule AND rule.enabled
      AND r.patient_id = s.patient_id AND r.vital_type_id = s.vital_type_id
      AND evidence_kind = CASE rule.rule_type
          WHEN 'THRESHOLD' THEN 'THRESHOLD'
          WHEN 'TREND_CONSECUTIVE' THEN 'TREND'
          WHEN 'PERSISTENCE' THEN 'PERSISTENCE'
          WHEN 'BASELINE_DEVIATION' THEN 'BASELINE'
      END
      AND octet_length(details::text) <= 8192;

    INSERT INTO public.alert AS a
        (patient_id, vital_type_id, primary_rule_id, clinician_id, severity, status, triggered_at, last_triggered_at)
    VALUES (event.patient_id, event.vital_type_id, target_rule, event.clinician_id,
            event.severity, 'NEW', event.recorded_at, event.recorded_at)
    ON CONFLICT (patient_id, primary_rule_id) WHERE status <> 'RESOLVED'
    DO UPDATE SET last_triggered_at = greatest(a.last_triggered_at, excluded.last_triggered_at)
    RETURNING a.alert_id INTO affected_alert;
    alerts := 1;

    INSERT INTO public.alert_evidence
        (alert_id, reading_id, rule_id, evidence_type, observed_value, baseline_value,
         deviation_value, evidence_details, evaluated_at)
    VALUES (affected_alert, target_reading, target_rule, evidence_kind, observed, baseline,
            observed - baseline, details || jsonb_build_object('source_reading_id', target_reading), clock_timestamp())
    ON CONFLICT DO NOTHING;
    GET DIAGNOSTICS evidence = ROW_COUNT;

    -- The existing notification uniqueness rules decide whether each in-app
    -- notification is new. Dispatch only rows returned by this insert.
    WITH inserted AS (
        INSERT INTO public.notification
            (patient_id, recipient_patient_id, recipient_clinician_id,
             notification_type, priority, title, message, alert_id)
        SELECT event.patient_id, recipients.patient_id, recipients.clinician_id,
               'CLINICAL_ALERT',
               CASE event.severity WHEN 'CRITICAL' THEN 'URGENT' WHEN 'HIGH' THEN 'HIGH' ELSE 'NORMAL' END,
               'Clinical alert triggered', 'A monitored vital reading matched an active clinical rule.',
               affected_alert
        FROM (VALUES (event.patient_id, NULL::bigint), (NULL::bigint, event.clinician_id))
            AS recipients(patient_id, clinician_id)
        ON CONFLICT DO NOTHING
        RETURNING notification_id
    )
    SELECT count(*), array_agg(notification_id) INTO generated, new_notifications FROM inserted;

    UPDATE public.notification
    SET status = 'SENT', sent_at = clock_timestamp()
    WHERE notification_id = ANY(new_notifications) AND status = 'PENDING';
    GET DIAGNOSTICS dispatched = ROW_COUNT;
    RETURN NEXT;
END
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA simulation FROM PUBLIC;

GRANT SELECT ON simulation.eligible_schedule, simulation.eligible_rule, simulation.checkpoint
TO vitanex_simulation;
GRANT SELECT (singleton, enabled) ON simulation.execution_control TO vitanex_simulation;
GRANT EXECUTE ON FUNCTION
    simulation.in_scope(bigint),
    simulation.plan_slots(jsonb, boolean),
    simulation.insert_reading(bigint, timestamptz, boolean, jsonb),
    simulation.count_pending(timestamptz, timestamptz),
    simulation.process_occurrences(jsonb, timestamptz, timestamptz),
    simulation.record_alert(bigint, bigint, text, numeric, numeric, jsonb),
    simulation.finish_batch(boolean, timestamptz)
TO vitanex_simulation;

COMMIT;
