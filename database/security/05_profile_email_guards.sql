BEGIN;

CREATE OR REPLACE FUNCTION public.vitanex_account_email_guard()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $function$
DECLARE
    profile_email text;
BEGIN
    IF NEW.role = 'PATIENT' THEN
        SELECT email
        INTO profile_email
        FROM public.patient
        WHERE patient_id = NEW.patient_id;

    ELSIF NEW.role = 'CLINICIAN' THEN
        SELECT email
        INTO profile_email
        FROM public.clinician
        WHERE clinician_id = NEW.clinician_id;

    ELSE
        RAISE EXCEPTION 'Invalid account role';
    END IF;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Account profile not found';
    END IF;

    IF NEW.email IS DISTINCT FROM profile_email THEN
        RAISE EXCEPTION 'Account email must equal profile email';
    END IF;

    RETURN NEW;
END;
$function$;


CREATE OR REPLACE FUNCTION public.vitanex_profile_email_guard()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $function$
BEGIN
    IF TG_TABLE_NAME = 'patient' THEN

        IF EXISTS (
            SELECT 1
            FROM public.user_account a
            JOIN public.patient p
                ON p.patient_id = a.patient_id
            WHERE p.patient_id = NEW.patient_id
              AND a.email IS DISTINCT FROM p.email
        ) THEN
            RAISE EXCEPTION
                'Update profile/account email together';
        END IF;

    ELSIF TG_TABLE_NAME = 'clinician' THEN

        IF EXISTS (
            SELECT 1
            FROM public.user_account a
            JOIN public.clinician c
                ON c.clinician_id = a.clinician_id
            WHERE c.clinician_id = NEW.clinician_id
              AND a.email IS DISTINCT FROM c.email
        ) THEN
            RAISE EXCEPTION
                'Update profile/account email together';
        END IF;

    ELSE
        RAISE EXCEPTION 'Unexpected profile table';
    END IF;

    RETURN NULL;
END;
$function$;

REVOKE ALL ON FUNCTION
    public.vitanex_account_email_guard()
FROM PUBLIC;

REVOKE ALL ON FUNCTION
    public.vitanex_profile_email_guard()
FROM PUBLIC;

COMMIT;