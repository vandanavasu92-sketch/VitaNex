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
COMMIT;
