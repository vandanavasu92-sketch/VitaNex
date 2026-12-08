-- Optimize scheduled reading occurrence SELECT authorization.
-- Preserve existing authorization functions and service BYPASSRLS.

BEGIN;

ALTER POLICY sel_scheduled_reading_occurrence
ON public.scheduled_reading_occurrence
USING (
    CASE current_setting('role')
        WHEN 'vitanex_patient' THEN
            public.vitanex_owner_scheduled_reading_occurrence(schedule_id)
            = public.vitanex_patient_identity()
        WHEN 'vitanex_clinician' THEN
            public.vitanex_is_assigned(
                public.vitanex_owner_scheduled_reading_occurrence(schedule_id)
            )
        ELSE false
    END
);

COMMIT;
