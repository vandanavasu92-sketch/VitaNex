BEGIN;

-- Allow clinicians to create monitoring plans for assigned patients.

GRANT INSERT (
    patient_id,
    clinician_id,
    plan_name,
    start_date,
    end_date,
    status
)
ON public.monitoring_plan
TO vitanex_clinician;

-- Restrict updates to editable monitoring plan attributes.

GRANT UPDATE (
    plan_name,
    start_date,
    end_date,
    status
)
ON public.monitoring_plan
TO vitanex_clinician;

-- Restrict plan creation to the authenticated clinician's patients.

CREATE POLICY ins_monitoring_plan_clinician
ON public.monitoring_plan
FOR INSERT
TO vitanex_clinician
WITH CHECK (
    public.vitanex_is_assigned(patient_id)
    AND clinician_id = public.vitanex_clinician_identity()
);

-- Restrict plan updates to assigned patients and clinician-owned plans.

CREATE POLICY upd_monitoring_plan_clinician
ON public.monitoring_plan
FOR UPDATE
TO vitanex_clinician
USING (
    public.vitanex_is_assigned(patient_id)
    AND clinician_id = public.vitanex_clinician_identity()
)
WITH CHECK (
    public.vitanex_is_assigned(patient_id)
    AND clinician_id = public.vitanex_clinician_identity()
);


-- Allow clinicians to create monitoring schedules.

GRANT INSERT (
    plan_id,
    vital_type_id,
    frequency_type,
    scheduled_time,
    days_of_week,
    interval_minutes,
    grace_period_minutes,
    escalation_delay_minutes,
    expected_source,
    device_id,
    schedule_status
)
ON public.monitoring_schedule
TO vitanex_clinician;

-- Restrict updates to editable schedule attributes.

GRANT UPDATE (
    frequency_type,
    scheduled_time,
    days_of_week,
    interval_minutes,
    grace_period_minutes,
    escalation_delay_minutes,
    expected_source,
    device_id,
    schedule_status
)
ON public.monitoring_schedule
TO vitanex_clinician;

-- Restrict schedule creation to clinician-owned active plans.

CREATE POLICY ins_monitoring_schedule_clinician
ON public.monitoring_schedule
FOR INSERT
TO vitanex_clinician
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM public.monitoring_plan p
        WHERE p.plan_id = monitoring_schedule.plan_id
          AND p.clinician_id = public.vitanex_clinician_identity()
          AND public.vitanex_is_assigned(p.patient_id)
          AND p.status = 'ACTIVE'
    )
    AND schedule_status = 'ACTIVE'
);

-- Restrict schedule updates to clinician-owned active plans.

CREATE POLICY upd_monitoring_schedule_clinician
ON public.monitoring_schedule
FOR UPDATE
TO vitanex_clinician
USING (
    EXISTS (
        SELECT 1
        FROM public.monitoring_plan p
        WHERE p.plan_id = monitoring_schedule.plan_id
          AND p.clinician_id = public.vitanex_clinician_identity()
          AND public.vitanex_is_assigned(p.patient_id)
          AND p.status = 'ACTIVE'
    )
    AND schedule_status IN ('ACTIVE', 'PAUSED')
)
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM public.monitoring_plan p
        WHERE p.plan_id = monitoring_schedule.plan_id
          AND p.clinician_id = public.vitanex_clinician_identity()
          AND public.vitanex_is_assigned(p.patient_id)
          AND p.status = 'ACTIVE'
    )
);

COMMIT;

-- Allow the system service to generate and evaluate scheduled occurrences.
BEGIN;

GRANT INSERT (
    schedule_id,
    due_at,
    grace_deadline_at,
    status
)
ON public.scheduled_reading_occurrence
TO vitanex_service;

GRANT UPDATE (
    status,
    matched_reading_id,
    completed_at,
    missed_at,
    last_evaluated_at
)
ON public.scheduled_reading_occurrence
TO vitanex_service;

COMMIT;

-- Allow the system service to preserve occurrence-specific requirements.
BEGIN;

GRANT INSERT (
    expected_source,
    expected_device_id,
    escalation_delay_minutes
)
ON public.scheduled_reading_occurrence
TO vitanex_service;

COMMIT;
