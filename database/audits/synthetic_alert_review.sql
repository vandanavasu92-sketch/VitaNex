-- Default: all alerts with identifiable synthetic provenance, plus a notification census.
-- Optional: psql -v alert_ids=641,952,1395,2279,2523 limits the review to those IDs.
\set ON_ERROR_STOP on
\if :{?alert_ids}
\else
\set alert_ids ''
\endif

BEGIN TRANSACTION READ ONLY;
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
SET LOCAL TIME ZONE 'UTC';

SELECT EXISTS (
    SELECT FROM pg_catalog.pg_class c
    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'simulation' AND c.relname = 'reading_origin'
      AND has_schema_privilege(n.oid, 'USAGE') AND has_table_privilege(c.oid, 'SELECT')
) AS include_simulation \gset
\if :include_simulation
\set read_origin_sql 'SELECT reading_id FROM simulation.reading_origin'
\else
\set read_origin_sql 'SELECT NULL::bigint AS reading_id WHERE false'
\endif

WITH requested AS (
    SELECT DISTINCT unnest(string_to_array(nullif(:'alert_ids', ''), ',')::bigint[]) AS alert_id
), origins AS MATERIALIZED (
    :read_origin_sql
), seed_history AS MATERIALIZED (
    SELECT DISTINCT h.alert_id
    FROM public.alert_status_history h JOIN public.alert a USING (alert_id)
    WHERE h.change_reason = 'Synthetic demo acknowledgement'
      AND h.changed_by_actor_type = 'CLINICIAN' AND h.changed_by_clinician_id = a.clinician_id
      AND h.previous_status = 'NEW' AND h.new_status = 'ACKNOWLEDGED'
      AND h.changed_at = a.triggered_at + interval '1 minute'
), provenance AS MATERIALIZED (
    SELECT e.alert_id, 'DEMO_EVIDENCE_MARKER' AS origin FROM public.alert_evidence e
    WHERE e.evidence_details @> '{"demo":true}'::jsonb
    UNION
    SELECT h.alert_id, 'DEMO_ACKNOWLEDGEMENT' FROM seed_history h
    UNION
    SELECT r.alert_id, 'DEMO_NOTE_MARKER' FROM public.clinical_review r
    JOIN public.clinical_note n USING (review_id)
    WHERE n.note_details @> '{"demo":true,"source":"clinical_demo_data"}'::jsonb
    UNION
    SELECT e.alert_id, 'SIMULATED_READING' FROM public.alert_evidence e JOIN origins o USING (reading_id)
), candidates AS (
    SELECT alert_id, array_agg(origin ORDER BY origin) AS origins FROM provenance GROUP BY alert_id
), scoped AS MATERIALIZED (
    SELECT a.*, p.clinician_id AS current_clinician_id,
           r.rule_type AS primary_rule_type, r.severity AS rule_severity_now,
           r.enabled AS rule_enabled_now, v.vital_name,
           coalesce(c.origins, ARRAY[]::text[]) AS origins
    FROM public.alert a
    JOIN public.patient p USING (patient_id)
    JOIN public.alert_rule r ON r.rule_id = a.primary_rule_id
    JOIN public.vital_type v ON v.vital_type_id = a.vital_type_id
    LEFT JOIN candidates c USING (alert_id)
    WHERE (nullif(:'alert_ids', '') IS NULL AND c.alert_id IS NOT NULL)
       OR a.alert_id IN (SELECT alert_id FROM requested)
), seed_limits(vital_type_id, low_limit, high_limit) AS (
    -- Both known seed revisions create these thresholds without a context filter.
    VALUES (1,55,180), (2,45,120), (3,90,100), (4,65,250), (5,35,39), (6,35,250), (7,8,30)
), patterns AS (
    SELECT '^-?[0-9]{1,18}([.][0-9]{1,36})?$' AS decimal_number
), evidence AS MATERIALIZED (
    SELECT a.alert_id, e.evidence_id, e.reading_id, e.evidence_type, e.evaluated_at,
           e.observed_value, e.baseline_value, e.deviation_value, e.evidence_details AS details,
           e.rule_id, r.rule_type, r.measured_component, r.low_limit, r.high_limit,
           r.context_type, r.context_value, r.enabled, v.recorded_at,
           CASE WHEN r.measured_component = 'SYSTOLIC' THEN bp.systolic
                WHEN r.measured_component = 'DIASTOLIC' THEN bp.diastolic
                ELSE v.numeric_value END AS recorded_value,
           (v.patient_id = a.patient_id AND v.vital_type_id = a.vital_type_id
            AND v.quality_status = 'VALID' AND v.recorded_at <= e.evaluated_at
            AND rp.patient_id = a.patient_id AND r.vital_type_id = a.vital_type_id) AS valid_link,
           (r.context_type IS NULL OR EXISTS (
               SELECT FROM public.reading_context c WHERE c.reading_id = e.reading_id
                 AND c.context_type = r.context_type AND c.context_value = r.context_value
           )) AS current_context_matches,
           (h.alert_id IS NOT NULL AND e.rule_id = a.primary_rule_id AND r.rule_type = 'THRESHOLD'
            AND e.evidence_details @> '{"demo":true}'::jsonb AND e.evaluated_at = v.recorded_at
            AND (e.evidence_details->>'source_reading_id' = e.reading_id::text
                 OR (NOT (e.evidence_details ? 'source_reading_id')
                     AND e.evidence_details @> '{"supporting_reading":true}'::jsonb))) AS known_seed,
           s.low_limit AS seed_low, s.high_limit AS seed_high
    FROM scoped a
    JOIN public.alert_evidence e USING (alert_id)
    JOIN public.alert_rule r ON r.rule_id = e.rule_id
    JOIN public.monitoring_plan rp ON rp.plan_id = r.plan_id
    LEFT JOIN public.vital_reading v ON v.reading_id = e.reading_id
    LEFT JOIN public.blood_pressure_detail bp ON bp.reading_id = e.reading_id
    LEFT JOIN seed_history h ON h.alert_id = a.alert_id
    LEFT JOIN seed_limits s ON s.vital_type_id = a.vital_type_id
), parameters AS (
    SELECT e.*, p.decimal_number,
           CASE WHEN details->>'low_limit' ~ p.decimal_number THEN (details->>'low_limit')::numeric END AS captured_low,
           CASE WHEN details->>'high_limit' ~ p.decimal_number THEN (details->>'high_limit')::numeric END AS captured_high,
           CASE WHEN details->>'threshold' ~ p.decimal_number THEN (details->>'threshold')::numeric END AS captured_threshold,
           CASE WHEN details->>'count' ~ '^[1-9][0-9]{0,4}$' THEN (details->>'count')::integer END AS captured_count,
           CASE WHEN details->>'deviation_percent' ~ p.decimal_number THEN (details->>'deviation_percent')::numeric END AS captured_deviation,
           CASE WHEN details->>'required_percent' ~ p.decimal_number THEN (details->>'required_percent')::numeric END AS required_deviation,
           details->>'direction' AS direction,
           (details ?& ARRAY['component','low_limit','high_limit']
            AND details->>'component' IS NOT DISTINCT FROM measured_component
            AND (details->'low_limit' = 'null'::jsonb OR details->>'low_limit' ~ p.decimal_number)
            AND (details->'high_limit' = 'null'::jsonb OR details->>'high_limit' ~ p.decimal_number)) AS threshold_snapshot
    FROM evidence e CROSS JOIN patterns p
), snapshots AS (
    SELECT p.*,
           CASE WHEN known_seed THEN seed_low WHEN threshold_snapshot THEN captured_low END AS effective_low,
           CASE WHEN known_seed THEN seed_high WHEN threshold_snapshot THEN captured_high END AS effective_high,
           deviation.min_possible, deviation.max_possible,
           samples.value_count, samples.numeric_count, samples.first_value, samples.all_cross
    FROM parameters p
    CROSS JOIN LATERAL (
        -- Stored baseline/deviation round to hundredths. The captured percentage should
        -- agree with some baseline in that rounding interval before it can be trusted.
        SELECT 100 * greatest(abs(p.observed_value - p.baseline_value) - 0.005, 0)
                    / nullif(abs(p.baseline_value) + 0.005, 0) AS min_possible,
               100 * (abs(p.observed_value - p.baseline_value) + 0.005)
                    / nullif(greatest(abs(p.baseline_value) - 0.005, 0), 0) AS max_possible
    ) deviation
    LEFT JOIN LATERAL (
        SELECT count(*) AS value_count, count(value) AS numeric_count,
               max(value) FILTER (WHERE position = 1) AS first_value,
               bool_and(CASE p.direction WHEN 'ABOVE' THEN value > p.captured_threshold
                                         WHEN 'BELOW' THEN value < p.captured_threshold END) AS all_cross
        FROM (
            SELECT position, CASE WHEN entry ~ p.decimal_number THEN entry::numeric END AS value
            FROM jsonb_array_elements_text(CASE
                WHEN p.rule_type IN ('TREND_CONSECUTIVE', 'PERSISTENCE')
                 AND jsonb_typeof(p.details->'values') = 'array' THEN p.details->'values'
                ELSE '[]'::jsonb END) WITH ORDINALITY AS j(entry, position)
        ) parsed
    ) samples ON TRUE
), assessed AS MATERIALIZED (
    SELECT s.*,
           CASE
               WHEN rule_type <> 'THRESHOLD' OR recorded_value IS NULL THEN NULL
               WHEN recorded_value < low_limit OR recorded_value > high_limit THEN 'MATCHES_CURRENT_RULE'
               ELSE 'WITHIN_CURRENT_LIMITS'
           END AS current_threshold_finding,
           CASE
               WHEN known_seed THEN 'RECONSTRUCTED_SEED_CONFIG'
               WHEN rule_type = 'THRESHOLD' AND threshold_snapshot THEN 'CAPTURED_THRESHOLD'
               WHEN rule_type IN ('TREND_CONSECUTIVE','PERSISTENCE') AND captured_threshold IS NOT NULL
                   THEN 'CAPTURED_SEQUENCE'
               WHEN rule_type = 'BASELINE_DEVIATION' AND captured_deviation IS NOT NULL
                   THEN 'CAPTURED_BASELINE'
               ELSE 'UNAVAILABLE'
           END AS rule_basis,
           CASE
               WHEN valid_link IS NOT TRUE OR recorded_value IS NULL
                 OR observed_value IS DISTINCT FROM recorded_value
                 OR (details ? 'source_reading_id' AND
                     (details->>'source_reading_id') IS DISTINCT FROM reading_id::text)
                 OR evidence_type <> CASE rule_type WHEN 'TREND_CONSECUTIVE' THEN 'TREND'
                                     WHEN 'BASELINE_DEVIATION' THEN 'BASELINE' ELSE rule_type END
                   THEN 'REVIEW_EVIDENCE_LINK_OR_VALUE'
               WHEN known_seed IS NOT TRUE AND current_context_matches IS NOT TRUE
                   THEN 'REVIEW_HISTORICAL_CONTEXT'
               WHEN rule_type = 'THRESHOLD' THEN CASE
                   WHEN known_seed IS NOT TRUE AND threshold_snapshot IS NOT TRUE
                       THEN 'REVIEW_HISTORICAL_THRESHOLD'
                   WHEN (effective_low IS NULL AND effective_high IS NULL)
                     OR effective_low >= effective_high THEN 'REVIEW_HISTORICAL_THRESHOLD'
                   WHEN observed_value < effective_low OR observed_value > effective_high THEN 'SUPPORTED'
                   ELSE 'UNSUPPORTED' END
               WHEN rule_type IN ('TREND_CONSECUTIVE','PERSISTENCE') THEN CASE
                   WHEN direction IS NULL OR direction NOT IN ('ABOVE','BELOW')
                     OR captured_threshold IS NULL OR captured_count IS NULL
                     OR value_count <> captured_count OR numeric_count <> captured_count
                     OR first_value IS DISTINCT FROM observed_value THEN 'REVIEW_HISTORICAL_SEQUENCE'
                   WHEN all_cross THEN 'SUPPORTED'
                   ELSE 'UNSUPPORTED' END
               WHEN rule_type = 'BASELINE_DEVIATION' THEN CASE
                   WHEN direction IS NULL OR direction NOT IN ('ABOVE','BELOW')
                     OR baseline_value IS NULL OR abs(baseline_value) <= 0.005
                     OR abs(observed_value - baseline_value) <= 0.005
                     OR deviation_value IS NULL OR abs(deviation_value - (observed_value - baseline_value)) > 0.01
                     OR captured_deviation IS NULL OR required_deviation IS NULL
                     OR required_deviation <= 0 OR captured_deviation NOT BETWEEN min_possible AND max_possible
                       THEN 'REVIEW_HISTORICAL_BASELINE'
                   WHEN captured_deviation >= required_deviation
                     AND (direction = 'ABOVE' AND observed_value > baseline_value
                          OR direction = 'BELOW' AND observed_value < baseline_value) THEN 'SUPPORTED'
                   ELSE 'UNSUPPORTED' END
               ELSE 'REVIEW_HISTORICAL_RULE'
           END AS finding
    FROM snapshots s
), counts AS (
    SELECT alert_id, count(*) AS evidence_count,
           count(*) FILTER (WHERE finding = 'SUPPORTED') AS supported,
           count(*) FILTER (WHERE finding = 'UNSUPPORTED') AS unsupported,
           count(*) FILTER (WHERE finding LIKE 'REVIEW_%') AS needs_review
    FROM assessed GROUP BY alert_id
), classified AS MATERIALIZED (
    SELECT a.*, coalesce(c.evidence_count, 0) AS evidence_count,
           coalesce(c.supported, 0) AS supported, coalesce(c.unsupported, 0) AS unsupported,
           coalesce(c.needs_review, 0) AS needs_review,
           CASE
               WHEN cardinality(a.origins) = 0 OR c.evidence_count IS NULL THEN 'MANUAL_REVIEW'
               WHEN c.supported = c.evidence_count THEN 'VALID'
               WHEN c.supported > 0 AND c.unsupported > 0 THEN 'PARTIALLY_SUPPORTED'
               WHEN c.unsupported = c.evidence_count THEN 'FULLY_UNSUPPORTED'
               ELSE 'MANUAL_REVIEW'
           END AS classification
    FROM scoped a LEFT JOIN counts c USING (alert_id)
), review_work AS (
    SELECT a.*, CASE
        WHEN a.status = 'RESOLVED' THEN 'PRESERVE_RESOLVED'
        WHEN a.classification = 'VALID' THEN 'PRESERVE_SUPPORTED'
        WHEN a.classification = 'FULLY_UNSUPPORTED' THEN 'REVIEW_SYNTHETIC_RESOLUTION'
        ELSE 'PRESERVE_PENDING_REVIEW'
    END AS proposed_action
    FROM classified a
), summaries AS (
    SELECT CASE grouping(severity, status, vital_type_id, patient_id, primary_rule_type)
               WHEN 31 THEN 'ALL'
               WHEN 15 THEN 'BY_SEVERITY'
               WHEN 23 THEN 'BY_STATUS'
               WHEN 27 THEN 'BY_VITAL'
               WHEN 29 THEN 'BY_PATIENT'
               WHEN 30 THEN 'BY_RULE_TYPE'
               WHEN 2 THEN 'BY_SEVERITY_STATUS_VITAL_RULE'
           END AS summary_dimension,
           severity, status, vital_type_id, patient_id, primary_rule_type, classification,
           count(*) AS alert_count, sum(evidence_count) AS evidence_count, sum(needs_review) AS evidence_needing_review
    FROM classified
    GROUP BY classification, GROUPING SETS (
        (), (severity), (status), (vital_type_id), (patient_id), (primary_rule_type),
        (severity, status, vital_type_id, primary_rule_type)
    )
), records AS (
    SELECT a.alert_id,
           ARRAY(SELECT h.history_id FROM public.alert_status_history h WHERE h.alert_id = a.alert_id
                 ORDER BY h.changed_at, h.history_id) AS history_ids,
           ARRAY(SELECT r.review_id FROM public.clinical_review r WHERE r.alert_id = a.alert_id
                 ORDER BY r.review_id) AS review_ids,
           ARRAY(SELECT n.note_id FROM public.clinical_note n JOIN public.clinical_review r USING (review_id)
                 WHERE r.alert_id = a.alert_id ORDER BY n.note_id) AS note_ids,
           ARRAY(SELECT f.followup_id FROM public.follow_up f JOIN public.clinical_review r USING (review_id)
                 WHERE r.alert_id = a.alert_id ORDER BY f.followup_id) AS follow_up_ids,
           ARRAY(SELECT n.notification_id FROM public.notification n
                 WHERE n.alert_id = a.alert_id OR n.followup_id IN (
                     SELECT f.followup_id FROM public.follow_up f JOIN public.clinical_review r USING (review_id)
                     WHERE r.alert_id = a.alert_id
                 ) ORDER BY n.notification_id) AS notification_ids
    FROM classified a
)
SELECT section, alert_id, proposed_action, report
FROM (
    SELECT 0 AS ordering, 'SCOPE'::text AS section, NULL::bigint AS alert_id, NULL::text AS proposed_action,
           jsonb_build_object('read_only', current_setting('transaction_read_only'),
               'simulator_provenance_available', :'include_simulation'::boolean, 'requested_alert_ids', nullif(:'alert_ids',''),
               'alerts_audited', (SELECT count(*) FROM classified),
               'fully_unsupported_open_alerts', (SELECT count(*) FROM review_work WHERE proposed_action = 'REVIEW_SYNTHETIC_RESOLUTION'),
               'candidate_status_transitions', (SELECT coalesce(sum(4 - public.vitanex_status_rank(status)), 0)
                   FROM review_work WHERE proposed_action = 'REVIEW_SYNTHETIC_RESOLUTION')) AS report
    UNION ALL
    SELECT 1, 'SUMMARY', NULL, NULL, to_jsonb(s) FROM summaries s
    UNION ALL
    SELECT 2, 'ALERT', a.alert_id, a.proposed_action,
           to_jsonb(a) || (to_jsonb(r) - 'alert_id') ||
           jsonb_build_object('severity_differs_from_current_rule', a.severity <> a.rule_severity_now)
    FROM review_work a JOIN records r USING (alert_id)
    UNION ALL
    SELECT 2, 'ALERT', q.alert_id, 'NOT_FOUND', jsonb_build_object('classification', 'MANUAL_REVIEW')
    FROM requested q WHERE NOT EXISTS (SELECT FROM scoped a WHERE a.alert_id = q.alert_id)
    UNION ALL
    SELECT 3, 'EVIDENCE', e.alert_id, NULL,
           jsonb_build_object('evidence_id', e.evidence_id, 'reading_id', e.reading_id, 'rule_id', e.rule_id,
               'finding', e.finding, 'rule_basis', e.rule_basis, 'evidence_type', e.evidence_type,
               'rule_type', e.rule_type, 'recorded_at', e.recorded_at, 'evaluated_at', e.evaluated_at,
               'observed_value', e.observed_value, 'recorded_value', e.recorded_value,
               'component', e.measured_component, 'baseline_value', e.baseline_value,
               'captured_deviation_percent', e.captured_deviation, 'required_deviation_percent', e.required_deviation,
               'captured_sequence_count', e.captured_count, 'captured_sequence_threshold', e.captured_threshold,
               'captured_direction', e.direction, 'effective_low', e.effective_low, 'effective_high', e.effective_high,
               'limits_differ_from_current', CASE WHEN e.rule_type = 'THRESHOLD'
                    AND (e.known_seed OR e.threshold_snapshot)
                    THEN (e.effective_low, e.effective_high) IS DISTINCT FROM (e.low_limit, e.high_limit) END,
               'current_low', e.low_limit, 'current_high', e.high_limit, 'current_context_type', e.context_type,
               'current_context_value', e.context_value, 'current_context_matches', e.current_context_matches,
               'current_threshold_finding', e.current_threshold_finding, 'rule_enabled_now', e.enabled)
    FROM assessed e
) output
ORDER BY ordering, alert_id, report->'evidence_id', report->>'classification';

-- The old seed repeated a source-free reminder template. Groups include
-- distinct notification IDs and all states without proposing any deletion.
WITH unlinked AS (
    SELECT n.*,
           (n.notification_type = 'UPCOMING_READING' AND n.priority = 'LOW'
            AND n.recipient_patient_id = n.patient_id
            AND n.title = 'Upcoming reading reminder'
            AND n.message = 'Please complete your next scheduled reading.') IS TRUE AS legacy_seed_signature
    FROM public.notification n
    WHERE num_nonnulls(n.alert_id, n.followup_id, n.occurrence_id, n.device_event_id) = 0
      AND (nullif(:'alert_ids','') IS NULL OR n.patient_id IN (
          SELECT patient_id FROM public.alert
          WHERE alert_id = ANY(string_to_array(nullif(:'alert_ids',''), ',')::bigint[])
      ))
), repeated AS (
    SELECT patient_id, recipient_patient_id, recipient_clinician_id, notification_type, legacy_seed_signature,
           count(*) AS notification_count, array_agg(notification_id ORDER BY notification_id) AS notification_ids,
           min(created_at) AS first_created_at, max(created_at) AS last_created_at,
           count(*) FILTER (WHERE status = 'PENDING') AS pending,
           count(*) FILTER (WHERE status = 'SENT') AS sent,
           count(*) FILTER (WHERE status = 'READ') AS read,
           count(*) FILTER (WHERE status = 'CANCELLED') AS cancelled
    FROM unlinked
    GROUP BY patient_id, recipient_patient_id, recipient_clinician_id, notification_type, title, message, legacy_seed_signature
    HAVING count(*) > 1
)
SELECT section, report
FROM (
    SELECT 0 AS ordering, 'UNLINKED_NOTIFICATION_SUMMARY' AS section, jsonb_build_object(
        'unlinked_rows', (SELECT count(*) FROM unlinked),
        'legacy_seed_signature_rows', (SELECT count(*) FROM unlinked WHERE legacy_seed_signature),
        'repeated_groups', (SELECT count(*) FROM repeated),
        'legacy_seed_signature_repeated_groups', (SELECT count(*) FROM repeated WHERE legacy_seed_signature),
        'rows_in_repeated_groups', (SELECT coalesce(sum(notification_count),0) FROM repeated)
    ) AS report
    UNION ALL
    SELECT 1, 'UNLINKED_NOTIFICATION_GROUP', to_jsonb(r) FROM repeated r
) output
ORDER BY ordering, report->'patient_id', report->'notification_ids';

ROLLBACK;
