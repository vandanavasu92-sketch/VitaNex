-- VitaNex Phase 2 Member 1 triggers and supporting functions only.
-- Requires Member 1 tables to exist.
BEGIN;

CREATE OR REPLACE FUNCTION vitanex_validate_dob() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.date_of_birth>CURRENT_DATE THEN RAISE EXCEPTION 'Date of birth cannot be in future'; END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION vitanex_check_schedule_device() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_id BIGINT;
BEGIN
 IF NEW.device_id IS NOT NULL THEN
  SELECT patient_id INTO owner_id FROM monitoring_plan WHERE plan_id=NEW.plan_id;
  IF NOT EXISTS (SELECT 1 FROM device WHERE device_id=NEW.device_id AND patient_id=owner_id) THEN
   RAISE EXCEPTION 'Schedule device does not belong to monitoring plan patient';
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION vitanex_check_plan_clinician() RETURNS trigger
LANGUAGE plpgsql SET search_path=public AS $$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM patient p WHERE p.patient_id=NEW.patient_id AND p.clinician_id=NEW.clinician_id) THEN
  RAISE EXCEPTION 'Plan clinician must be assigned to patient';
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION vitanex_apply_device_event() RETURNS trigger
LANGUAGE plpgsql SET search_path=public AS $$
DECLARE new_status text;
BEGIN
 new_status := CASE NEW.event_type
  WHEN 'CONNECTED' THEN 'CONNECTED' WHEN 'RECONNECTED' THEN 'CONNECTED'
  WHEN 'SYNC_SUCCESS' THEN 'CONNECTED' WHEN 'DISCONNECTED' THEN 'DISCONNECTED'
  WHEN 'LOW_BATTERY' THEN 'LOW_BATTERY' WHEN 'SYNC_FAILURE' THEN 'SYNC_ERROR'
  WHEN 'SENSOR_ERROR' THEN 'SENSOR_ERROR' WHEN 'NOT_WORN' THEN 'NOT_WORN' ELSE NULL END;
 IF new_status IS NOT NULL THEN
  UPDATE device d SET current_status=new_status,
    last_sync_at=CASE WHEN NEW.event_type='SYNC_SUCCESS' THEN NEW.occurred_at ELSE d.last_sync_at END
  WHERE d.device_id=NEW.device_id AND
    NOT EXISTS(SELECT 1 FROM device_status_history h
      WHERE h.device_id=NEW.device_id AND (h.occurred_at,h.device_event_id)>(NEW.occurred_at,NEW.device_event_id));
 END IF;
 RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION vitanex_account_email_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=public AS $$
DECLARE profile_email text; profile_status text;
BEGIN
 IF NEW.role='PATIENT' THEN
  SELECT email,account_status INTO profile_email,profile_status FROM patient WHERE patient_id=NEW.patient_id;
 ELSE
  SELECT email,account_status INTO profile_email,profile_status FROM clinician WHERE clinician_id=NEW.clinician_id;
 END IF;
 IF NEW.email<>profile_email THEN RAISE EXCEPTION 'Account email must equal profile email'; END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION vitanex_profile_email_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=public AS $$
DECLARE profile_id bigint; profile_email text;
BEGIN
 IF TG_TABLE_NAME='patient' THEN
  profile_id:=NEW.patient_id;
  SELECT email INTO profile_email FROM user_account WHERE patient_id=profile_id;
 ELSE
  profile_id:=NEW.clinician_id;
  SELECT email INTO profile_email FROM user_account WHERE clinician_id=profile_id;
 END IF;
 IF FOUND AND profile_email<>NEW.email THEN
  -- Deferred trigger NEW may be stale after more profile updates; query live row instead.
  IF TG_TABLE_NAME='patient' THEN
   IF EXISTS(SELECT 1 FROM user_account a JOIN patient p ON p.patient_id=a.patient_id
      WHERE p.patient_id=profile_id AND a.email<>p.email) THEN RAISE EXCEPTION 'Update profile/account email together'; END IF;
  ELSE
   IF EXISTS(SELECT 1 FROM user_account a JOIN clinician c ON c.clinician_id=a.clinician_id
      WHERE c.clinician_id=profile_id AND a.email<>c.email) THEN RAISE EXCEPTION 'Update profile/account email together'; END IF;
  END IF;
 END IF;
 RETURN NULL;
END $$;

CREATE TRIGGER trg_patient_dob BEFORE INSERT OR UPDATE OF date_of_birth ON patient
 FOR EACH ROW EXECUTE FUNCTION vitanex_validate_dob();

CREATE TRIGGER trg_schedule_device BEFORE INSERT OR UPDATE ON monitoring_schedule
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_schedule_device();

CREATE TRIGGER trg_plan_clinician BEFORE INSERT OR UPDATE OF patient_id,clinician_id ON monitoring_plan
 FOR EACH ROW EXECUTE FUNCTION vitanex_check_plan_clinician();

CREATE TRIGGER trg_device_latest AFTER INSERT ON device_status_history
 FOR EACH ROW EXECUTE FUNCTION vitanex_apply_device_event();

CREATE TRIGGER trg_account_email
BEFORE INSERT OR UPDATE OF email, role, patient_id, clinician_id
ON user_account
FOR EACH ROW
EXECUTE FUNCTION vitanex_account_email_guard();

CREATE CONSTRAINT TRIGGER ct_patient_account_email AFTER UPDATE OF email ON patient
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION vitanex_profile_email_guard();

CREATE CONSTRAINT TRIGGER ct_clinician_account_email AFTER UPDATE OF email ON clinician
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION vitanex_profile_email_guard();

COMMIT;

-- Reset the effective timestamp when monitoring requirements change.
CREATE OR REPLACE FUNCTION vitanex_set_schedule_effective_from()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    IF ROW(
        NEW.frequency_type,
        NEW.scheduled_time,
        NEW.days_of_week,
        NEW.interval_minutes,
        NEW.grace_period_minutes,
        NEW.escalation_delay_minutes,
        NEW.expected_source,
        NEW.device_id,
        NEW.schedule_status
    ) IS DISTINCT FROM ROW(
        OLD.frequency_type,
        OLD.scheduled_time,
        OLD.days_of_week,
        OLD.interval_minutes,
        OLD.grace_period_minutes,
        OLD.escalation_delay_minutes,
        OLD.expected_source,
        OLD.device_id,
        OLD.schedule_status
    ) THEN
        NEW.effective_from := clock_timestamp();
    ELSIF NEW.effective_from IS DISTINCT FROM OLD.effective_from THEN
        NEW.effective_from := clock_timestamp();
    ELSE
        NEW.effective_from := OLD.effective_from;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_schedule_effective_from
BEFORE UPDATE ON public.monitoring_schedule
FOR EACH ROW
EXECUTE FUNCTION vitanex_set_schedule_effective_from();

-- Cancel future pending occurrences when monitoring requirements change.
CREATE OR REPLACE FUNCTION vitanex_cancel_changed_schedule_occurrences()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF NEW.effective_from IS DISTINCT FROM OLD.effective_from THEN
        UPDATE public.scheduled_reading_occurrence
        SET status = 'CANCELLED',
            last_evaluated_at = clock_timestamp()
        WHERE schedule_id = NEW.schedule_id
          AND status = 'PENDING'
          AND due_at >= NEW.effective_from;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_cancel_changed_schedule_occurrences
AFTER UPDATE ON public.monitoring_schedule
FOR EACH ROW
EXECUTE FUNCTION vitanex_cancel_changed_schedule_occurrences();

REVOKE ALL ON FUNCTION
    public.vitanex_cancel_changed_schedule_occurrences()
FROM PUBLIC;

-- Refresh monitoring requirements when plan dates or status change.
CREATE OR REPLACE FUNCTION vitanex_refresh_plan_occurrences()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF ROW(NEW.start_date, NEW.end_date, NEW.status)
       IS DISTINCT FROM
       ROW(OLD.start_date, OLD.end_date, OLD.status) THEN

        UPDATE public.monitoring_schedule
        SET effective_from = clock_timestamp()
        WHERE plan_id = NEW.plan_id
          AND schedule_status IN ('ACTIVE', 'PAUSED');

    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_refresh_plan_occurrences
AFTER UPDATE OF start_date, end_date, status
ON public.monitoring_plan
FOR EACH ROW
EXECUTE FUNCTION vitanex_refresh_plan_occurrences();

REVOKE ALL ON FUNCTION
    public.vitanex_refresh_plan_occurrences()
FROM PUBLIC;

-- Serialize monitoring modifications and occurrence generation.
CREATE OR REPLACE FUNCTION vitanex_lock_monitoring_lifecycle()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(72631, 2);
    RETURN NULL;
END;
$$;

CREATE TRIGGER trg_lock_monitoring_plan_lifecycle
BEFORE INSERT OR UPDATE OR DELETE
ON public.monitoring_plan
FOR EACH STATEMENT
EXECUTE FUNCTION vitanex_lock_monitoring_lifecycle();

CREATE TRIGGER trg_lock_monitoring_schedule_lifecycle
BEFORE INSERT OR UPDATE OR DELETE
ON public.monitoring_schedule
FOR EACH STATEMENT
EXECUTE FUNCTION vitanex_lock_monitoring_lifecycle();
