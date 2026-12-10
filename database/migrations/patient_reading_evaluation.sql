BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'vitanex_reading_evaluator') THEN
        CREATE ROLE vitanex_reading_evaluator NOLOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    IF EXISTS (
        SELECT FROM pg_roles r WHERE r.rolname = 'vitanex_reading_evaluator'
          AND (r.rolcanlogin OR r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
               OR r.rolreplication OR r.rolbypassrls
               OR EXISTS (SELECT FROM pg_auth_members m WHERE m.member = r.oid))
    ) THEN
        RAISE EXCEPTION 'The reading evaluator role must be restricted';
    END IF;
END
$$;

CREATE SCHEMA reading_evaluation;
REVOKE ALL ON SCHEMA reading_evaluation FROM PUBLIC;
GRANT USAGE ON SCHEMA reading_evaluation TO vitanex_reading_evaluator;

CREATE TABLE reading_evaluation.job (
    reading_id bigint PRIMARY KEY REFERENCES public.vital_reading(reading_id) ON DELETE CASCADE,
    ready_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    completed_at timestamptz,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    claim_txid xid8,
    CHECK (completed_at IS NULL OR claim_txid IS NULL)
);
CREATE INDEX reading_evaluation_pending ON reading_evaluation.job (ready_at, reading_id)
WHERE completed_at IS NULL;
CREATE UNIQUE INDEX reading_evaluation_transaction_claim ON reading_evaluation.job (claim_txid)
WHERE claim_txid IS NOT NULL;

CREATE FUNCTION reading_evaluation.enqueue_patient_reading()
RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF current_setting('role') = 'vitanex_patient'
       AND NEW.patient_id = public.vitanex_patient_identity()
       AND NEW.quality_status = 'VALID' AND NEW.vital_type_id BETWEEN 1 AND 7 THEN
        INSERT INTO reading_evaluation.job (reading_id) VALUES (NEW.reading_id);
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER trg_enqueue_patient_reading_evaluation
AFTER INSERT ON public.vital_reading
FOR EACH ROW EXECUTE FUNCTION reading_evaluation.enqueue_patient_reading();

CREATE FUNCTION reading_evaluation.claim(target_reading bigint)
RETURNS TABLE (reading_id bigint, patient_id bigint, vital_type_id smallint, numeric_value numeric,
               recorded_at timestamptz, systolic smallint, diastolic smallint)
LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    WITH candidate AS (
        SELECT j.reading_id
        FROM reading_evaluation.job j
        WHERE j.completed_at IS NULL AND j.claim_txid IS NULL AND j.ready_at <= statement_timestamp()
          AND (target_reading IS NULL OR j.reading_id = target_reading)
        ORDER BY j.ready_at, j.reading_id LIMIT 1 FOR UPDATE SKIP LOCKED
    ), claimed AS (
        UPDATE reading_evaluation.job j SET claim_txid = pg_current_xact_id()
        FROM candidate c WHERE j.reading_id = c.reading_id RETURNING j.reading_id
    )
    SELECT r.reading_id, r.patient_id, r.vital_type_id, r.numeric_value, r.recorded_at, b.systolic, b.diastolic
    FROM claimed c JOIN public.vital_reading r USING (reading_id)
    LEFT JOIN public.blood_pressure_detail b USING (reading_id)
$$;

-- A claim is usable only within the transaction that locked its queue row.
CREATE FUNCTION reading_evaluation.claimed_reading()
RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT reading_id FROM reading_evaluation.job
    WHERE claim_txid = pg_current_xact_id_if_assigned() AND completed_at IS NULL
$$;

CREATE FUNCTION reading_evaluation.can_read(sample_patient bigint, sample_vital smallint)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT EXISTS (
        SELECT FROM public.vital_reading r
        WHERE r.reading_id = reading_evaluation.claimed_reading()
          AND r.patient_id = sample_patient AND r.vital_type_id = sample_vital
    )
$$;

GRANT USAGE ON SCHEMA public TO vitanex_reading_evaluator;
GRANT SELECT (reading_id, patient_id, vital_type_id, numeric_value, recorded_at, quality_status)
    ON public.vital_reading TO vitanex_reading_evaluator;
GRANT SELECT (reading_id, systolic, diastolic) ON public.blood_pressure_detail TO vitanex_reading_evaluator;
GRANT SELECT (reading_id, context_type, context_value) ON public.reading_context TO vitanex_reading_evaluator;
CREATE POLICY reading_evaluation_scoped_history ON public.vital_reading FOR SELECT TO vitanex_reading_evaluator
    USING (reading_evaluation.can_read(patient_id, vital_type_id));
CREATE POLICY reading_evaluation_scoped_pressure ON public.blood_pressure_detail FOR SELECT TO vitanex_reading_evaluator
    USING (EXISTS (SELECT FROM public.vital_reading r WHERE r.reading_id = blood_pressure_detail.reading_id));
CREATE POLICY reading_evaluation_scoped_context ON public.reading_context FOR SELECT TO vitanex_reading_evaluator
    USING (EXISTS (SELECT FROM public.vital_reading r WHERE r.reading_id = reading_context.reading_id));

CREATE FUNCTION reading_evaluation.rules()
RETURNS SETOF public.alert_rule
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT ar.* FROM public.vital_reading r
    JOIN public.monitoring_plan p ON p.patient_id = r.patient_id
    JOIN public.alert_rule ar ON ar.plan_id = p.plan_id AND ar.vital_type_id = r.vital_type_id
    WHERE r.reading_id = reading_evaluation.claimed_reading() AND r.quality_status = 'VALID'
      AND p.status = 'ACTIVE' AND ar.enabled
      AND (r.recorded_at AT TIME ZONE 'UTC')::date >= p.start_date
      AND (p.end_date IS NULL OR (r.recorded_at AT TIME ZONE 'UTC')::date <= p.end_date)
    ORDER BY ar.rule_id
$$;

CREATE FUNCTION reading_evaluation.publish(target_rule bigint, kind text, observed numeric, baseline numeric, details jsonb)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    candidate record;
    episode bigint;
    affected_notifications bigint[];
BEGIN
    SELECT r.reading_id, r.patient_id, r.vital_type_id, r.recorded_at, p.clinician_id, ar.severity
    INTO STRICT candidate
    FROM public.vital_reading r JOIN public.patient p USING (patient_id)
    CROSS JOIN reading_evaluation.rules() ar
    WHERE r.reading_id = reading_evaluation.claimed_reading() AND ar.rule_id = target_rule
      AND kind = CASE ar.rule_type WHEN 'THRESHOLD' THEN 'THRESHOLD'
                                  WHEN 'TREND_CONSECUTIVE' THEN 'TREND'
                                  WHEN 'PERSISTENCE' THEN 'PERSISTENCE'
                                  WHEN 'BASELINE_DEVIATION' THEN 'BASELINE' END
      AND observed IS NOT NULL AND jsonb_typeof(details) = 'object' AND octet_length(details::text) <= 8192;

    INSERT INTO public.alert AS a
        (patient_id, vital_type_id, primary_rule_id, clinician_id, severity, status, triggered_at, last_triggered_at)
    VALUES (candidate.patient_id, candidate.vital_type_id, target_rule, candidate.clinician_id,
            candidate.severity, 'NEW', candidate.recorded_at, candidate.recorded_at)
    ON CONFLICT (patient_id, primary_rule_id) WHERE status <> 'RESOLVED'
    DO UPDATE SET last_triggered_at = greatest(a.last_triggered_at, excluded.last_triggered_at)
    RETURNING alert_id INTO episode;

    INSERT INTO public.alert_evidence
        (alert_id, reading_id, rule_id, evidence_type, observed_value, baseline_value,
         deviation_value, evidence_details, evaluated_at)
    VALUES (episode, candidate.reading_id, target_rule, kind, observed, baseline, observed - baseline,
            details || jsonb_build_object('source_reading_id', candidate.reading_id), clock_timestamp())
    ON CONFLICT DO NOTHING;

    WITH new_notifications AS (
        INSERT INTO public.notification
            (patient_id, recipient_patient_id, recipient_clinician_id, notification_type, priority, title, message, alert_id)
        SELECT candidate.patient_id, recipient.patient_id, recipient.clinician_id, 'CLINICAL_ALERT',
               CASE candidate.severity WHEN 'CRITICAL' THEN 'URGENT' WHEN 'HIGH' THEN 'HIGH' ELSE 'NORMAL' END,
               'Clinical alert triggered', 'A monitored vital reading matched an active clinical rule.', episode
        FROM (VALUES (candidate.patient_id, NULL::bigint), (NULL::bigint, candidate.clinician_id))
            AS recipient(patient_id, clinician_id)
        ON CONFLICT DO NOTHING
        RETURNING notification_id
    )
    SELECT array_agg(notification_id) INTO affected_notifications FROM new_notifications;

    UPDATE public.notification SET status = 'SENT', sent_at = clock_timestamp()
    WHERE notification_id = ANY(affected_notifications) AND status = 'PENDING';
END
$$;

CREATE FUNCTION reading_evaluation.complete(succeeded boolean)
RETURNS void
LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    UPDATE reading_evaluation.job
    SET completed_at = CASE WHEN succeeded THEN clock_timestamp() END,
        ready_at = CASE WHEN succeeded THEN ready_at
                        ELSE clock_timestamp() + make_interval(secs => least(900, 5 * (1 << least(attempts, 8)))) END,
        attempts = least(attempts, 30) + 1,
        claim_txid = NULL
    WHERE reading_id = reading_evaluation.claimed_reading() AND succeeded IS NOT NULL
$$;

-- A client that exits without completing its claim must roll back.
CREATE FUNCTION reading_evaluation.check_claim_released()
RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF EXISTS (SELECT FROM reading_evaluation.job j WHERE j.reading_id = NEW.reading_id
               AND j.claim_txid IS NOT NULL) THEN
        RAISE EXCEPTION 'Reading evaluation claim was not released';
    END IF;
    RETURN NULL;
END
$$;

CREATE CONSTRAINT TRIGGER trg_reading_evaluation_claim_released
AFTER UPDATE ON reading_evaluation.job DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW WHEN (NEW.claim_txid IS NOT NULL)
EXECUTE FUNCTION reading_evaluation.check_claim_released();

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA reading_evaluation FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reading_evaluation.claim(bigint), reading_evaluation.rules(),
    reading_evaluation.can_read(bigint, smallint), reading_evaluation.publish(bigint, text, numeric, numeric, jsonb),
    reading_evaluation.complete(boolean) TO vitanex_reading_evaluator;

COMMIT;
