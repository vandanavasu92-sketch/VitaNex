-- Apply as the owner of the simulation schema and functions.
BEGIN;

-- Serialize this policy change with simulator batches and allowlist updates.
SELECT pg_catalog.pg_advisory_xact_lock(72631, 3);

ALTER TABLE simulation.execution_control
    ADD COLUMN expires_at timestamptz NOT NULL DEFAULT TIMESTAMPTZ '2026-12-26 00:00:00+00',
    ADD COLUMN write_txid xid8,
    ADD CONSTRAINT simulation_expiration_cap CHECK (expires_at <= TIMESTAMPTZ '2026-12-26 00:00:00+00');

GRANT SELECT (expires_at) ON simulation.execution_control TO vitanex_simulation;

CREATE FUNCTION simulation.check_commit_deadline()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    deadline timestamptz;
BEGIN
    SELECT expires_at INTO deadline FROM simulation.execution_control WHERE singleton;
    IF deadline IS NULL OR clock_timestamp() >= deadline THEN
        RAISE EXCEPTION 'Simulation database write deadline has passed' USING ERRCODE = '55000';
    END IF;
    RETURN NULL;
END;
$$;

REVOKE EXECUTE ON FUNCTION simulation.check_commit_deadline() FROM PUBLIC;

-- Queue one deadline check at transaction end, including transactions that
-- invoke a privileged write function without advancing the checkpoint.
CREATE CONSTRAINT TRIGGER simulation_commit_deadline
AFTER UPDATE ON simulation.execution_control
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW WHEN (OLD.write_txid IS DISTINCT FROM NEW.write_txid)
EXECUTE FUNCTION simulation.check_commit_deadline();

CREATE OR REPLACE FUNCTION simulation.lock_writes()
RETURNS void
LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    policy simulation.execution_control%ROWTYPE;
BEGIN
    PERFORM pg_advisory_xact_lock(72631, 3);
    SELECT * INTO policy FROM simulation.execution_control WHERE singleton FOR SHARE;
    IF policy.enabled IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'Simulation database writes are disabled' USING ERRCODE = '55000';
    END IF;
    PERFORM pg_advisory_xact_lock(72631, 2);
    IF clock_timestamp() >= policy.expires_at THEN
        RAISE EXCEPTION 'Simulation database write deadline has passed' USING ERRCODE = '55000';
    END IF;
    IF policy.write_txid IS DISTINCT FROM pg_current_xact_id() THEN
        UPDATE simulation.execution_control SET write_txid = pg_current_xact_id() WHERE singleton;
    END IF;
END;
$$;

COMMIT;
