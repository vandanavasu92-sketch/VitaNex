# Clinical workflow integration notes

- API router registration is included in `backend/main.py`.
- Worker state is persisted in PostgreSQL, not in a generated repository file.
- Background notification dispatch currently marks rows SENT; an external email/SMS transport is not implemented.
- React components must be mounted by the existing frontend application; this repository snapshot contains placeholder frontend directories rather than a complete React app.
- Worker access to upstream source tables must be provisioned by the database owner using least privilege.
- Demo data SQL requires upstream demo patients, plans, schedules, and valid readings. Use a disposable database only.

## Monitoring expiry decision (December 3, 2026)

- Accept and display vital readings outside the monitoring schedule window. The dashboard derives EXPIRED from the plan dates without automatically persisting COMPLETED.
- Incoming abnormal readings should remain eligible for applicable clinical alert rules after the schedule end date. The current evaluator selects enabled rules on stored ACTIVE plans without an end-date filter; COMPLETED or CANCELLED plans do not contribute rules. No fallback rule mechanism or automatic status transition is added in this checkpoint.
- Intended behavior: scheduled obligations and adherence are bounded by the monitoring period; overdue occurrences created within the valid period may still be processed. Schedule visibility, occurrence handling and the dedicated post-end-date alert workflow need targeted runtime verification.
- The integration run logged `REVIEW: expired plan endpoint returns 200`; this is not a failed assertion. The endpoint contract and stored versus effective status remain review items. No functional changes were made to resolve them.
- See [integration results](../tests/INTEGRATION_README.md). Real email/SMS delivery, frontend integration and hosting are not verified by the 16 passing groups.
