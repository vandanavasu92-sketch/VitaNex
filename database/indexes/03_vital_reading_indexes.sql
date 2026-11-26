-- Supports patient vital-reading history ordered newest first.
BEGIN;

CREATE INDEX ix_vital_reading_patient_history
ON public.vital_reading (
    patient_id,
    recorded_at DESC,
    reading_id DESC
);

COMMIT;
