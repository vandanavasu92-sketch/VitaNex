-- Supports device status history ordered newest first.
BEGIN;

CREATE INDEX ix_device_status_history_device_time
ON public.device_status_history (
    device_id,
    occurred_at DESC,
    device_event_id DESC
);

COMMIT;
