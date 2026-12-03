BEGIN;

-- Allow clinicians to update only their contact information.
GRANT UPDATE (email, phone)
ON public.clinician
TO vitanex_clinician;

-- Allow clinicians to update only their own profile.
CREATE POLICY upd_clinician_own_profile
ON public.clinician
FOR UPDATE
TO vitanex_clinician
USING (
    clinician_id = public.vitanex_clinician_identity()
)
WITH CHECK (
    clinician_id = public.vitanex_clinician_identity()
);

COMMIT;