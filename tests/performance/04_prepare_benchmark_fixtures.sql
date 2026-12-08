
-- Phase 7: Prepare representative synthetic benchmark fixtures.
-- Execute ONLY against vitanex_performance_test.
-- Preserve existing constraints, triggers and security policies.

\set ON_ERROR_STOP on

BEGIN;

-- Safety checks.
DO $$
BEGIN
    IF current_database() <> 'vitanex_performance_test' THEN
        RAISE EXCEPTION 'Incorrect performance database';
    END IF;

    IF (SELECT COUNT(*) FROM public.notification) <> 12600 THEN
        RAISE EXCEPTION 'Unexpected notification record count';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.notification
        WHERE status <> 'PENDING'
    ) THEN
        RAISE EXCEPTION 'Expected fresh PENDING notification fixtures';
    END IF;
END $$;

-- Transition 80% of notifications from PENDING to SENT.
UPDATE public.notification
SET status = 'SENT',
    sent_at = created_at + INTERVAL '1 minute',
    read_at = NULL
WHERE notification_id % 10 >= 2
  AND status = 'PENDING';

-- Transition 60% of all notifications from SENT to READ.
UPDATE public.notification
SET status = 'READ',
    read_at = sent_at + INTERVAL '5 minutes'
WHERE notification_id % 10 >= 4
  AND status = 'SENT';

-- Validate the prepared fixtures before committing.
DO $$
BEGIN
    IF (SELECT COUNT(*) FROM public.notification
        WHERE status = 'PENDING') <> 2520
    OR (SELECT COUNT(*) FROM public.notification
        WHERE status = 'SENT') <> 2520
    OR (SELECT COUNT(*) FROM public.notification
        WHERE status = 'READ') <> 7560 THEN
        RAISE EXCEPTION 'Unexpected notification distribution';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.notification
        WHERE recipient_patient_id = 1
          AND status IN ('SENT', 'READ')
    ) OR NOT EXISTS (
        SELECT 1 FROM public.notification
        WHERE recipient_clinician_id = 1
          AND status IN ('SENT', 'READ')
    ) THEN
        RAISE EXCEPTION 'Missing benchmark inbox records';
    END IF;
END $$;

COMMIT;

-- Refresh planner statistics.
ANALYZE public.notification;

-- Verify overall distribution.
SELECT status, COUNT(*)
FROM public.notification
GROUP BY status
ORDER BY status;

-- Verify benchmark-specific distribution.
SELECT
    status,
    COUNT(*) FILTER (
        WHERE recipient_patient_id = 1
    ) AS patient_1,
    COUNT(*) FILTER (
        WHERE recipient_clinician_id = 1
    ) AS clinician_1
FROM public.notification
GROUP BY status
ORDER BY status;
