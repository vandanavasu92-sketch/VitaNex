-- Full-snapshot, read-only compatibility audit. The launcher requires the production identity.
\set ON_ERROR_STOP on
\pset pager off
\timing on
\set audit_incomplete false
\if :{?export_receipt_cutoff}
\else
  -- Latest received_at in the original generated vital_reading.csv.
  \set export_receipt_cutoff '2026-09-17 00:04:19+00'
\endif

BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '120s';
SET LOCAL idle_in_transaction_session_timeout = '30s';
SET LOCAL search_path = pg_catalog, public;
SET LOCAL TIME ZONE 'UTC';

\echo Connection and audit snapshot
\conninfo
SELECT current_database() AS database, session_user AS login_role, current_user AS effective_role,
       version() AS postgres_version, current_setting('transaction_read_only') AS read_only,
       current_setting('transaction_isolation') AS isolation,
       current_setting('statement_timeout') AS statement_timeout,
       current_setting('lock_timeout') AS lock_timeout,
       transaction_timestamp() AS snapshot_utc, :'export_receipt_cutoff'::timestamptz AS export_receipt_cutoff_utc;
\if :{?expected_database}
SELECT (current_database() = :'expected_database' AND session_user = :'expected_operator'
        AND current_user = :'expected_operator' AND current_setting('transaction_read_only') = 'on'
        AND current_setting('server_version_num')::integer / 10000 = 18) AS identity_ok
\gset
\if :identity_ok
  \echo Database identity and read-only mode verified
\else
  \echo AUDIT STOPPED: unexpected database, role, PostgreSQL major or transaction mode
  ROLLBACK;
  \quit
\endif
\endif

\echo Validation definitions and migration status
\x on
SAVEPOINT catalog_check;
\set ON_ERROR_STOP off
WITH expected(object_type, name, fingerprint) AS (
    -- Fingerprints of the migration definitions installed in the PostgreSQL 18.7 fixture.
    VALUES ('CHECK', 'ck_vital_reading_values', '5e9ff0375231c65a097d40f218fd0072'),
           ('CHECK', 'ck_vital_reading_valid_range', 'efb95665f06c5fe372902b624280dcbb'),
           ('FUNCTION', 'vitanex_validate_blood_pressure', '978fd4aac78fe14c6fdd78b25c728524'),
           ('FUNCTION', 'vitanex_validate_steps', 'a3efc79062402195828909aba3489ad7'),
           ('FUNCTION', 'vitanex_validate_sleep', 'd16a0a5616891be7265e2d0e02f33f46')
),
actual AS (
    SELECT 'CHECK' AS object_type, conname AS name, pg_get_constraintdef(oid) AS definition,
           convalidated AS validated
    FROM pg_constraint WHERE conrelid = 'public.vital_reading'::regclass
      AND conname IN (SELECT name FROM expected WHERE object_type = 'CHECK')
    UNION ALL
    SELECT 'FUNCTION', p.proname, pg_get_functiondef(p.oid), NULL
    FROM pg_proc AS p JOIN pg_namespace AS n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public' AND p.pronargs = 0
      AND p.proname IN (SELECT name FROM expected WHERE object_type = 'FUNCTION')
),
checks AS (
    SELECT e.object_type, e.name, a.validated, a.definition,
           coalesce(md5(regexp_replace(a.definition, ' NOT VALID$', '')) = e.fingerprint, false) AS matches_migration
    FROM expected AS e LEFT JOIN actual AS a USING (object_type, name)
)
SELECT CASE
           WHEN bool_and(matches_migration) OVER () THEN 'INSTALLED'
           WHEN bool_or(matches_migration) OVER () THEN 'PARTIAL OR DIVERGENT'
           ELSE 'NOT INSTALLED OR DEFINITIONS DIFFER'
       END AS migration_status,
       object_type, name, validated, matches_migration, definition
FROM checks ORDER BY object_type, name;
\if :ERROR
  \echo INCOMPLETE: catalog definitions, SQLSTATE :SQLSTATE
  \set audit_incomplete true
  ROLLBACK TO SAVEPOINT catalog_check;
\endif
\set ON_ERROR_STOP on
RELEASE SAVEPOINT catalog_check;
\x off

\echo Structured reading trigger definitions and state
SAVEPOINT trigger_check;
\set ON_ERROR_STOP off
WITH expected(name) AS (
    VALUES ('ct_blood_pressure_detail'), ('ct_blood_pressure_detail_delete'), ('ct_blood_pressure_reading'),
           ('ct_steps_detail'), ('ct_steps_reading'), ('ct_sleep_detail'), ('ct_sleep_reading')
)
SELECT e.name AS trigger_name, t.tgrelid::regclass AS relation, t.tgenabled AS enabled,
       t.tgdeferrable AS deferrable, t.tginitdeferred AS initially_deferred,
       pg_get_triggerdef(t.oid) AS definition
FROM expected AS e
LEFT JOIN pg_trigger AS t ON t.tgname = e.name AND t.tgrelid IN (
    'public.vital_reading'::regclass, 'public.blood_pressure_detail'::regclass,
    'public.step_aggregate'::regclass, 'public.sleep_session'::regclass
)
ORDER BY e.name;
\if :ERROR
  \echo INCOMPLETE: structured trigger definitions, SQLSTATE :SQLSTATE
  \set audit_incomplete true
  ROLLBACK TO SAVEPOINT trigger_check;
\endif
\set ON_ERROR_STOP on
RELEASE SAVEPOINT trigger_check;

\echo Reading totals and incompatibilities (one full reading scan)
\echo After-export counts use received_at after the latest receipt in the original generated export.
\echo An incompatible row may appear under multiple reasons. Examples show up to three distinct IDs.
SAVEPOINT reading_check;
\set ON_ERROR_STOP off
WITH limits(vital_type_id, minimum, maximum) AS (
    VALUES (2,20,300), (3,1,100), (4,10,1000), (5,25,45), (6,1,500), (7,1,100)
),
aggregates AS (
    SELECT r.vital_type_id, issue.reason, count(*) AS readings,
           count(*) FILTER (WHERE r.quality_status = 'VALID') AS valid,
           count(*) FILTER (WHERE r.received_at > :'export_receipt_cutoff'::timestamptz) AS after_export,
           count(*) FILTER (WHERE r.quality_status = 'VALID'
                             AND r.received_at > :'export_receipt_cutoff'::timestamptz) AS valid_after_export,
           min(r.reading_id) AS first_id, max(r.reading_id) AS last_id,
           min(r.reading_id) FILTER (WHERE r.received_at > :'export_receipt_cutoff'::timestamptz) AS after_export_id
    FROM public.vital_reading AS r
    LEFT JOIN limits AS l USING (vital_type_id)
    LEFT JOIN public.blood_pressure_detail AS bp ON r.vital_type_id = 1 AND bp.reading_id = r.reading_id
    LEFT JOIN public.step_aggregate AS steps ON r.vital_type_id = 8 AND steps.reading_id = r.reading_id
    LEFT JOIN public.sleep_session AS sleep ON r.vital_type_id = 9 AND sleep.reading_id = r.reading_id
    CROSS JOIN LATERAL unnest(array_remove(ARRAY[
        'TOTAL',
        CASE WHEN r.numeric_value IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
             THEN 'Non-finite scalar' END,
        CASE WHEN r.vital_type_id = 4 AND NOT (
                 (r.numeric_value IS NOT NULL AND r.raw_value IS NULL)
                 OR (r.numeric_value IS NULL AND r.raw_value IS NOT NULL AND r.raw_value IN ('HI', 'LO'))
             ) THEN 'Invalid glucose shape' END,
        CASE WHEN r.vital_type_id IN (2, 3, 5, 6, 7)
                  AND (r.numeric_value IS NULL OR r.raw_value IS NOT NULL)
             THEN 'Missing or incompatible scalar fields' END,
        CASE WHEN r.vital_type_id IN (1, 8, 9) AND (r.numeric_value IS NOT NULL OR r.raw_value IS NOT NULL)
             THEN 'Unexpected scalar fields on structured vital' END,
        CASE WHEN r.quality_status = 'VALID'
                  AND r.numeric_value NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
                  AND r.numeric_value NOT BETWEEN l.minimum AND l.maximum
             THEN 'Scalar outside bounds' END,
        CASE WHEN r.quality_status = 'VALID' AND (
                 (r.vital_type_id = 1 AND bp.reading_id IS NULL)
                 OR (r.vital_type_id = 8 AND steps.reading_id IS NULL)
                 OR (r.vital_type_id = 9 AND sleep.reading_id IS NULL)
             ) THEN 'Missing VALID detail' END,
        CASE WHEN r.quality_status = 'VALID' AND bp.systolic NOT BETWEEN 40 AND 300
             THEN 'Systolic outside bounds' END,
        CASE WHEN r.quality_status = 'VALID' AND bp.diastolic NOT BETWEEN 20 AND 200
             THEN 'Diastolic outside bounds' END,
        CASE WHEN r.quality_status = 'VALID' AND bp.systolic <= bp.diastolic
             THEN 'BP ordering' END,
        CASE WHEN r.quality_status = 'VALID' AND steps.total_steps NOT BETWEEN 0 AND 100000
             THEN 'Steps outside bounds' END,
        CASE WHEN r.quality_status = 'VALID' AND NOT isfinite(steps.activity_date)
             THEN 'Non-finite Steps activity date' END,
        CASE WHEN r.quality_status = 'VALID' AND isfinite(steps.activity_date)
                  AND steps.activity_date > transaction_timestamp()::date
             THEN 'Future Steps activity date (UTC)' END,
        CASE WHEN r.quality_status = 'VALID' AND (NOT isfinite(sleep.sleep_start) OR NOT isfinite(sleep.sleep_end))
             THEN 'Non-finite sleep timestamp' END,
        CASE WHEN r.quality_status = 'VALID' AND isfinite(sleep.sleep_start) AND isfinite(sleep.sleep_end)
                  AND greatest(sleep.sleep_start, sleep.sleep_end) > transaction_timestamp()
             THEN 'Future sleep timestamp' END,
        CASE WHEN r.quality_status = 'VALID' AND isfinite(sleep.sleep_start) AND isfinite(sleep.sleep_end)
                  AND sleep.sleep_end <= sleep.sleep_start
             THEN 'Sleep timestamp ordering' END,
        CASE WHEN r.quality_status = 'VALID' AND isfinite(sleep.sleep_start) AND isfinite(sleep.sleep_end)
                  AND sleep.sleep_end > sleep.sleep_start THEN
             CASE WHEN EXTRACT(EPOCH FROM sleep.sleep_end - sleep.sleep_start) NOT BETWEEN 60 AND 86400
                  THEN 'Sleep elapsed duration outside bounds' END END
    ], NULL::text)) AS issue(reason)
    GROUP BY r.vital_type_id, issue.reason
)
SELECT v.vital_type_id, v.vital_name, coalesce(a.reason, 'TOTAL') AS reason,
       coalesce(a.readings, 0) AS readings, coalesce(a.valid, 0) AS valid,
       coalesce(a.after_export, 0) AS after_export, coalesce(a.valid_after_export, 0) AS valid_after_export,
       CASE WHEN a.reason <> 'TOTAL' THEN ARRAY(
           SELECT DISTINCT id FROM unnest(ARRAY[a.first_id, a.after_export_id, a.last_id]) AS ex(id)
           WHERE id IS NOT NULL ORDER BY id
       ) END AS example_reading_ids
FROM public.vital_type AS v LEFT JOIN aggregates AS a USING (vital_type_id)
ORDER BY v.vital_type_id, (coalesce(a.reason, 'TOTAL') <> 'TOTAL'), a.reason;
\if :ERROR
  \echo INCOMPLETE: reading totals and incompatibilities, SQLSTATE :SQLSTATE
  \set audit_incomplete true
  ROLLBACK TO SAVEPOINT reading_check;
\endif
\set ON_ERROR_STOP on
RELEASE SAVEPOINT reading_check;

\echo Out-of-range or malformed absolute clinical limits (enabled and disabled rules)
\echo Configured low/high limits are shown even if an explicit trend or persistence threshold takes precedence.
SAVEPOINT rule_check;
\set ON_ERROR_STOP off
WITH limits(vital_type_id, component, minimum, maximum) AS (
    VALUES (1,'SYSTOLIC',40,300), (1,'DIASTOLIC',20,200),
           (2,NULL,20,300), (3,NULL,1,100), (4,NULL,10,1000),
           (5,NULL,25,45), (6,NULL,1,500), (7,NULL,1,100)
),
configured AS (
    SELECT r.rule_id, r.vital_type_id, r.measured_component, r.enabled, r.rule_type, l.minimum, l.maximum,
           setting.origin, setting.value
    FROM public.alert_rule AS r
    JOIN limits AS l ON l.vital_type_id = r.vital_type_id AND l.component IS NOT DISTINCT FROM r.measured_component
    CROSS JOIN LATERAL (VALUES
        ('low_limit', r.low_limit::text, r.low_limit IS NOT NULL),
        ('high_limit', r.high_limit::text, r.high_limit IS NOT NULL),
        ('rule_parameters.threshold', r.rule_parameters->>'threshold',
         r.rule_type IN ('TREND_CONSECUTIVE', 'PERSISTENCE') AND r.rule_parameters ? 'threshold')
    ) AS setting(origin, value, present)
    WHERE r.rule_type IN ('THRESHOLD', 'TREND_CONSECUTIVE', 'PERSISTENCE') AND setting.present
),
typed AS (
    SELECT *, CASE WHEN pg_input_is_valid(value, 'numeric') THEN value::numeric END AS absolute_value
    FROM configured
)
SELECT rule_id, vital_type_id, measured_component, enabled, rule_type, origin, absolute_value, minimum, maximum,
       CASE
           WHEN absolute_value IS NULL THEN 'Missing or malformed absolute threshold'
           WHEN absolute_value IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
                THEN 'Non-finite absolute threshold'
           ELSE 'Outside supported measurement range'
       END AS finding
FROM typed
WHERE absolute_value IS NULL OR absolute_value IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
   OR absolute_value NOT BETWEEN minimum AND maximum
ORDER BY rule_id, origin;
\if :ERROR
  \echo INCOMPLETE: clinical limits, SQLSTATE :SQLSTATE
  \set audit_incomplete true
  ROLLBACK TO SAVEPOINT rule_check;
\endif
\set ON_ERROR_STOP on
RELEASE SAVEPOINT rule_check;

SELECT round(EXTRACT(EPOCH FROM clock_timestamp() - transaction_timestamp()), 3) AS transaction_elapsed_seconds;
ROLLBACK;
\if :audit_incomplete
  \echo AUDIT RESULT: INCOMPLETE
\else
  \echo AUDIT RESULT: COMPLETE
\endif
