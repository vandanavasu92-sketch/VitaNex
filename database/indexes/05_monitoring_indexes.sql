-- Support complete monitoring history, including cancelled occurrences.
-- Schedule-scoped retrieval with deterministic chronological pagination.

CREATE INDEX IF NOT EXISTS idx_occurrence_schedule_due
ON public.scheduled_reading_occurrence
(schedule_id, due_at DESC, occurrence_id DESC);
