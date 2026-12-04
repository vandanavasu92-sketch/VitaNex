-- VitaNex Phase 2 / Member 1: security for core users, devices, monitoring.
-- Extracted from 04_roles_rls.sql, preserving existing role/policy behavior.
-- Run only after Member 1 tables and their dependencies are created.
-- Other members integrate their own policies and grants separately.
-- Must be executed by the database owner/admin. Not a standalone full-app security setup.
BEGIN;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='vitanex_patient') THEN CREATE ROLE vitanex_patient NOLOGIN; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='vitanex_clinician') THEN CREATE ROLE vitanex_clinician NOLOGIN; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='vitanex_auth') THEN CREATE ROLE vitanex_auth NOLOGIN; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='vitanex_service') THEN CREATE ROLE vitanex_service NOLOGIN BYPASSRLS; END IF;
END $$;

-- Restrict access to Member 1-owned tables. The team-level script must also
-- revoke PUBLIC privileges on all remaining application tables.
REVOKE ALL ON user_account, clinician, patient, device,
 device_status_history, monitoring_plan, monitoring_schedule FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO vitanex_patient,vitanex_clinician,vitanex_auth,vitanex_service;
GRANT SELECT,INSERT,UPDATE ON user_account TO vitanex_auth;
GRANT USAGE,SELECT ON SEQUENCE user_account_user_id_seq TO vitanex_auth;


-- Resolve identities only for the corresponding active database role.
-- Prevent conflicting session identities from expanding record access.

CREATE OR REPLACE FUNCTION vitanex_patient_identity()
RETURNS bigint
LANGUAGE sql STABLE SET search_path=public AS $$
    SELECT CASE
        WHEN current_setting('role') = 'vitanex_patient'
        THEN NULLIF(current_setting('app.patient_id', true), '')::bigint
        ELSE NULL
    END
$$;

CREATE OR REPLACE FUNCTION vitanex_clinician_identity()
RETURNS bigint
LANGUAGE sql STABLE SET search_path=public AS $$
    SELECT CASE
        WHEN current_setting('role') = 'vitanex_clinician'
        THEN NULLIF(current_setting('app.clinician_id', true), '')::bigint
        ELSE NULL
    END
$$;


CREATE OR REPLACE FUNCTION vitanex_is_assigned(pid bigint) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$
 SELECT EXISTS (SELECT 1 FROM patient p
 WHERE p.patient_id=pid AND p.clinician_id=vitanex_clinician_identity()) $$;
REVOKE ALL ON FUNCTION vitanex_is_assigned(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION vitanex_is_assigned(bigint) TO vitanex_patient,vitanex_clinician;
CREATE OR REPLACE FUNCTION vitanex_can_see_patient(pid bigint) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$
 SELECT (vitanex_patient_identity() IS NOT NULL AND pid=vitanex_patient_identity())
 OR vitanex_is_assigned(pid) $$;
REVOKE ALL ON FUNCTION vitanex_can_see_patient(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION vitanex_can_see_patient(bigint) TO vitanex_patient,vitanex_clinician;
CREATE OR REPLACE FUNCTION vitanex_owner_device_status_history(key bigint) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT x.patient_id FROM device x WHERE x.device_id=$1 $$;
REVOKE ALL ON FUNCTION vitanex_owner_device_status_history(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION vitanex_owner_device_status_history(bigint) TO vitanex_patient,vitanex_clinician;
CREATE OR REPLACE FUNCTION vitanex_owner_monitoring_schedule(key bigint) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT x.patient_id FROM monitoring_plan x WHERE x.plan_id=$1 $$;
REVOKE ALL ON FUNCTION vitanex_owner_monitoring_schedule(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION vitanex_owner_monitoring_schedule(bigint) TO vitanex_patient,vitanex_clinician;

ALTER TABLE patient ENABLE ROW LEVEL SECURITY;
ALTER TABLE clinician ENABLE ROW LEVEL SECURITY;
ALTER TABLE device ENABLE ROW LEVEL SECURITY;
ALTER TABLE device_status_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE monitoring_plan ENABLE ROW LEVEL SECURITY;
ALTER TABLE monitoring_schedule ENABLE ROW LEVEL SECURITY;

CREATE POLICY sel_patient ON patient FOR SELECT TO vitanex_patient,vitanex_clinician USING (vitanex_can_see_patient(patient_id));
CREATE POLICY sel_device ON device FOR SELECT TO vitanex_patient,vitanex_clinician USING (vitanex_can_see_patient(patient_id));
CREATE POLICY sel_device_status_history ON device_status_history FOR SELECT TO vitanex_patient,vitanex_clinician USING (vitanex_can_see_patient(vitanex_owner_device_status_history(device_id)));
CREATE POLICY sel_monitoring_plan ON monitoring_plan FOR SELECT TO vitanex_patient,vitanex_clinician USING (vitanex_can_see_patient(patient_id));
CREATE POLICY sel_monitoring_schedule ON monitoring_schedule FOR SELECT TO vitanex_patient,vitanex_clinician USING (vitanex_can_see_patient(vitanex_owner_monitoring_schedule(plan_id)));
CREATE POLICY sel_clinician ON clinician FOR SELECT TO vitanex_patient,vitanex_clinician USING (clinician_id=vitanex_clinician_identity() OR EXISTS (SELECT 1 FROM patient p WHERE p.clinician_id=clinician.clinician_id AND p.patient_id=vitanex_patient_identity()));

GRANT SELECT ON patient,device,device_status_history,monitoring_plan,monitoring_schedule,clinician TO vitanex_patient;
GRANT SELECT ON patient,device,device_status_history,monitoring_plan,monitoring_schedule,clinician TO vitanex_clinician;
GRANT UPDATE(email,phone) ON patient TO vitanex_patient;
CREATE POLICY upd_patient_profile ON patient FOR UPDATE TO vitanex_patient
 USING (patient_id=vitanex_patient_identity())
 WITH CHECK (patient_id=vitanex_patient_identity());
-- No direct end-user DELETE grants.
-- ============================================================
-- Phase 5 - Member 1: Patient Registration
-- ============================================================

CREATE OR REPLACE FUNCTION public.register_vitanex_patient(
    p_first_name TEXT,
    p_last_name TEXT,
    p_date_of_birth DATE,
    p_email TEXT,
    p_phone TEXT,
    p_password_hash TEXT
)
RETURNS TABLE(
    registered_patient_id BIGINT,
    assigned_clinician_id BIGINT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'pg_catalog', 'public'
AS $function$

DECLARE
    v_clinician_id BIGINT;
    v_patient_id BIGINT;
    v_email TEXT;

BEGIN
    v_email := lower(btrim(p_email));

    -- Validate required registration data.
    IF nullif(btrim(p_first_name), '') IS NULL
       OR nullif(btrim(p_last_name), '') IS NULL
       OR v_email IS NULL
       OR position('@' IN v_email) <= 1
       OR p_date_of_birth IS NULL
       OR p_date_of_birth > CURRENT_DATE
       OR p_password_hash IS NULL
       OR p_password_hash NOT LIKE '$argon2%'
    THEN
        RAISE EXCEPTION 'Invalid registration details';
    END IF;

    -- Serialize concurrent registrations.
    PERFORM pg_advisory_xact_lock(72631, 1);

    -- Avoid duplicate login and patient email addresses.
    IF EXISTS (
        SELECT 1 FROM public.user_account ua
        WHERE lower(ua.email) = v_email
    ) OR EXISTS (
        SELECT 1 FROM public.patient p
        WHERE lower(p.email) = v_email
    ) THEN
        RAISE EXCEPTION 'Email is already registered';
    END IF;

    -- Select active clinician with fewest assigned patients.
    SELECT c.clinician_id
    INTO v_clinician_id
    FROM public.clinician c
    LEFT JOIN public.patient p
        ON p.clinician_id = c.clinician_id
    WHERE c.account_status = 'ACTIVE'
    GROUP BY c.clinician_id
    ORDER BY COUNT(p.patient_id), c.clinician_id
    LIMIT 1;

    IF v_clinician_id IS NULL THEN
        RAISE EXCEPTION 'No active clinician available';
    END IF;

    -- Create patient.
    INSERT INTO public.patient (
        clinician_id,
        first_name,
        last_name,
        date_of_birth,
        email,
        phone,
        account_status
    )
    VALUES (
        v_clinician_id,
        btrim(p_first_name),
        btrim(p_last_name),
        p_date_of_birth,
        v_email,
        nullif(btrim(p_phone), ''),
        'ACTIVE'
    )
    RETURNING patient_id INTO v_patient_id;

    -- Create login account.
    INSERT INTO public.user_account (
        email,
        password_hash,
        role,
        patient_id,
        clinician_id,
        account_status
    )
    VALUES (
        v_email,
        p_password_hash,
        'PATIENT',
        v_patient_id,
        NULL,
        'ACTIVE'
    );

    registered_patient_id := v_patient_id;
    assigned_clinician_id := v_clinician_id;

    RETURN NEXT;
END;

$function$;
-- Patient registration function permissions.
REVOKE ALL ON FUNCTION public.register_vitanex_patient(
    TEXT, TEXT, DATE, TEXT, TEXT, TEXT
) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.register_vitanex_patient(
    TEXT, TEXT, DATE, TEXT, TEXT, TEXT
) TO vitanex_auth;

CREATE OR REPLACE FUNCTION public.vitanex_demo_verify_reset(
    p_role TEXT,
    p_account_id BIGINT,
    p_email TEXT,
    p_first_name TEXT,
    p_last_name TEXT,
    p_dob DATE
)
RETURNS BIGINT
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path TO 'pg_catalog', 'public'
AS $function$

    SELECT ua.user_id
    FROM public.user_account ua

    LEFT JOIN public.patient p
        ON p.patient_id = ua.patient_id
        AND ua.role = 'PATIENT'

    LEFT JOIN public.clinician c
        ON c.clinician_id = ua.clinician_id
        AND ua.role = 'CLINICIAN'

    WHERE ua.role = p_role
      AND ua.account_status = 'ACTIVE'
      AND lower(ua.email) = lower(btrim(p_email))
      AND (
          (
              p_role = 'PATIENT'
              AND p.patient_id = p_account_id
              AND p.account_status = 'ACTIVE'
              AND lower(p.email) = lower(btrim(p_email))
              AND lower(p.first_name) = lower(btrim(p_first_name))
              AND lower(p.last_name) = lower(btrim(p_last_name))
              AND p.date_of_birth = p_dob
          )
          OR
          (
              p_role = 'CLINICIAN'
              AND c.clinician_id = p_account_id
              AND c.account_status = 'ACTIVE'
              AND lower(c.email) = lower(btrim(p_email))
              AND lower(c.first_name) = lower(btrim(p_first_name))
              AND lower(c.last_name) = lower(btrim(p_last_name))
          )
      )
    LIMIT 1;

$function$;


-- Restrict password reset verification to the authentication role.

REVOKE ALL ON FUNCTION public.vitanex_demo_verify_reset(
    TEXT, BIGINT, TEXT, TEXT, TEXT, DATE
) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.vitanex_demo_verify_reset(
    TEXT, BIGINT, TEXT, TEXT, TEXT, DATE
) TO vitanex_auth;
COMMIT;
