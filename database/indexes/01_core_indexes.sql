-- VitaNex Phase 2 Member 1 integrity index (other indexes belong to Members 2/3).
BEGIN;
CREATE UNIQUE INDEX ux_one_active_monitoring_plan ON monitoring_plan(patient_id) WHERE status='ACTIVE';
COMMIT;
