BEGIN;

SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '10s';

-- The server-side API login may assume the scoped evaluator role explicitly.
-- Patient and clinician roles receive no evaluator membership or privileges.
GRANT vitanex_reading_evaluator TO vitanex_api
    WITH INHERIT FALSE, SET TRUE, ADMIN FALSE;

COMMIT;

-- Rollback after evaluation is disabled and active sessions have drained:
-- REVOKE vitanex_reading_evaluator FROM vitanex_api;
