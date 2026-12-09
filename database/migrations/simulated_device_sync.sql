-- Apply as the owner of the VitaNex application tables.
BEGIN;

CREATE FUNCTION public.vitanex_record_simulated_sync()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    device_row record;
    synchronized_at timestamptz;
    batch_id text;
BEGIN
    -- The existing application and simulator ingestion paths assume these
    -- roles explicitly. Owner-run historical imports are not live syncs.
    IF current_setting('role') NOT IN ('vitanex_patient', 'vitanex_simulation') THEN
        RETURN NEW;
    END IF;

    SELECT d.current_status, d.device_type, d.last_sync_at INTO device_row
    FROM public.device d
    WHERE d.device_id = NEW.device_id AND d.patient_id = NEW.patient_id
    FOR NO KEY UPDATE;
    IF NOT FOUND OR device_row.current_status NOT IN ('CONNECTED', 'LOW_BATTERY') THEN
        RETURN NEW;
    END IF;

    -- Match common/device_compatibility.py at the database boundary.
    IF NOT (CASE NEW.vital_type_id
        WHEN 1 THEN device_row.device_type = 'BP_MONITOR'
        WHEN 2 THEN device_row.device_type = 'SMARTWATCH'
        WHEN 3 THEN device_row.device_type IN ('PULSE_OXIMETER', 'SMARTWATCH')
        WHEN 4 THEN device_row.device_type IN ('GLUCOSE_METER', 'CGM')
        WHEN 5 THEN device_row.device_type = 'THERMOMETER'
        WHEN 6 THEN device_row.device_type = 'SMART_SCALE'
        WHEN 7 THEN device_row.device_type = 'RESPIRATORY_MONITOR'
        WHEN 8 THEN device_row.device_type IN ('FITNESS_TRACKER', 'SMARTWATCH')
        WHEN 9 THEN device_row.device_type IN ('SLEEP_TRACKER', 'SMARTWATCH')
        ELSE false
    END) THEN
        RETURN NEW;
    END IF;

    synchronized_at := clock_timestamp();
    batch_id := pg_current_xact_id()::text;
    IF device_row.last_sync_at > synchronized_at OR EXISTS (
        SELECT FROM public.device_status_history h
        WHERE h.device_id = NEW.device_id
          AND h.occurred_at >= transaction_timestamp()
          AND (h.occurred_at > synchronized_at
               OR (h.event_type = 'SYNC_SUCCESS' AND h.event_details->>'transaction_id' = batch_id))
    ) THEN
        RETURN NEW;
    END IF;

    INSERT INTO public.device_status_history
        (device_id, event_type, occurred_at, received_at, event_details)
    VALUES (NEW.device_id, 'SYNC_SUCCESS', synchronized_at, synchronized_at,
            jsonb_build_object('source', 'simulated_reading', 'transaction_id', batch_id));

    -- The existing event trigger records last_sync_at and marks success
    -- as connected. Simulated ingestion cannot establish battery recovery.
    IF device_row.current_status = 'LOW_BATTERY' THEN
        UPDATE public.device SET current_status = 'LOW_BATTERY'
        WHERE device_id = NEW.device_id AND current_status = 'CONNECTED';
    END IF;
    RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION public.vitanex_record_simulated_sync() FROM PUBLIC;

CREATE TRIGGER trg_record_simulated_sync
AFTER INSERT ON public.vital_reading
FOR EACH ROW WHEN (NEW.source = 'DEVICE' AND NEW.quality_status = 'VALID')
EXECUTE FUNCTION public.vitanex_record_simulated_sync();

COMMIT;
