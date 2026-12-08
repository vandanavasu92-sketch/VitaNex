-- VitaNex: Security hardening for privileged database functions.
-- Preserve existing function behavior, RLS policies and role permissions.
-- Prevent temporary schema objects from shadowing trusted application objects.
-- Restrict direct execution of privileged clinical trigger functions.

BEGIN;

-- Prevent untrusted roles from creating objects in the public schema.
-- Preserve schema usage and administrator ownership permissions.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- Core ownership and visibility helpers.

ALTER FUNCTION public.vitanex_is_assigned(bigint)
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_can_see_patient(bigint)
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_owner_device_status_history(bigint)
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_owner_monitoring_schedule(bigint)
    SET search_path = pg_catalog, public, pg_temp;

-- Clinical ownership helpers.

ALTER FUNCTION public.vitanex_owner_alert(bigint)
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_owner_alert_rule(bigint)
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_owner_scheduled_reading_occurrence(bigint)
    SET search_path = pg_catalog, public, pg_temp;

-- Authentication functions.

ALTER FUNCTION public.register_vitanex_patient(
    text, text, date, text, text, text
)
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_demo_verify_reset(
    text, bigint, text, text, text, date
)
    SET search_path = pg_catalog, public, pg_temp;

-- Monitoring lifecycle functions.

ALTER FUNCTION public.vitanex_cancel_changed_schedule_occurrences()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_refresh_plan_occurrences()
    SET search_path = pg_catalog, public, pg_temp;

-- Clinical integrity trigger functions.

ALTER FUNCTION public.vitanex_alert_initial_history()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_check_alert_consistency()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_check_alert_evidence()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_check_alert_rule_context()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_check_history_transition()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_check_notification_source()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_check_occurrence_match()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_check_review_patient()
    SET search_path = pg_catalog, public, pg_temp;

ALTER FUNCTION public.vitanex_sync_alert_from_history()
    SET search_path = pg_catalog, public, pg_temp;

-- Clinical trigger functions do not require public execution.
-- Existing database triggers retain their functionality.

REVOKE EXECUTE ON FUNCTION
    public.vitanex_alert_initial_history(),
    public.vitanex_check_alert_consistency(),
    public.vitanex_check_alert_evidence(),
    public.vitanex_check_alert_rule_context(),
    public.vitanex_check_history_transition(),
    public.vitanex_check_notification_source(),
    public.vitanex_check_occurrence_match(),
    public.vitanex_check_review_patient(),
    public.vitanex_sync_alert_from_history()
FROM PUBLIC;

-- Profile email guard functions already use a restricted search path
-- and explicitly qualified application tables.

COMMIT;
