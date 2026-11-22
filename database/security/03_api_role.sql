
-- Phase 4: FastAPI database connection role
-- Run after existing RLS role definitions.

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'vitanex_api'
    ) THEN
        CREATE ROLE vitanex_api
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOINHERIT
            NOBYPASSRLS;
    END IF;
END
$$;

GRANT CONNECT ON DATABASE vitanex TO vitanex_api;

GRANT vitanex_patient TO vitanex_api;
GRANT vitanex_clinician TO vitanex_api;
GRANT vitanex_auth TO vitanex_api;