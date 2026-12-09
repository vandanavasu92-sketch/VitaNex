-- New upcoming reminders require a linked occurrence. Legacy rows can still
-- be dispatched and marked read while retaining their original associations.
BEGIN;

CREATE OR REPLACE FUNCTION public.vitanex_require_upcoming_reading_occurrence()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF NEW.notification_type = 'UPCOMING_READING' AND NEW.occurrence_id IS NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'An upcoming reading notification requires an occurrence',
            CONSTRAINT = 'ck_notification_upcoming_occurrence';
    END IF;
    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.vitanex_require_upcoming_reading_occurrence() FROM PUBLIC;

CREATE OR REPLACE TRIGGER trg_notification_upcoming_occurrence
BEFORE INSERT OR UPDATE OF notification_type, occurrence_id ON public.notification
FOR EACH ROW EXECUTE FUNCTION public.vitanex_require_upcoming_reading_occurrence();

COMMIT;
