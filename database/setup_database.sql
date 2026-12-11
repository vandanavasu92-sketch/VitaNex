\set ON_ERROR_STOP on

\ir schema/01_core_tables.sql
\ir schema/02_vital_readings.sql
\ir schema/03_monitoring_schedule.sql
\ir schema/04_clinical_tables.sql

\ir indexes/01_core_indexes.sql
\ir indexes/02_clinical_indexes.sql
\ir indexes/03_vital_reading_indexes.sql
\ir indexes/04_device_history_indexes.sql
\ir indexes/05_monitoring_indexes.sql
\ir indexes/06_phase7_indexes.sql

\ir constraints/01_core_integrity.sql
\ir constraints/02_vital_reading_integrity.sql
\ir constraints/03_clinical_integrity.sql

\ir security/01_core_roles_rls.sql
\ir security/02_clinical_roles_rls.sql
\ir security/03_api_role.sql
\ir security/04_vital_roles_rls.sql
\ir security/05_profile_email_guards.sql
\ir security/06_clinician_profile_permissions.sql
\ir security/07_monitoring_permissions.sql

\ir security/08_function_security.sql
\ir security/09_occurrence_rls_optimization.sql
\ir migrations/incremental_simulation.sql
\ir migrations/simulated_device_sync.sql
\ir migrations/upcoming_reading_notification_integrity.sql
\ir migrations/simulation_write_expiration.sql
\ir migrations/patient_reading_evaluation.sql
\ir migrations/patient_reading_evaluation_api_role.sql
\ir migrations/vital_measurement_validation.sql
