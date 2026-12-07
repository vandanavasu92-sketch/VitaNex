# Clinical workflow integration notes

- API router registration is included in `backend/main.py`.
- The alert evaluator uses an in-memory cursor without durable checkpoint storage.
- Background notification dispatch currently marks rows SENT; an external email/SMS transport is not implemented.
- The clinical portal is integrated into the existing React application through frontend/App.jsx.
- Worker access to upstream source tables must be provisioned by the database owner using least privilege.
- Demo data SQL requires upstream demo patients, plans, schedules, and valid readings. Use a disposable database only.

## Monitoring expiry decision (December 3, 2026)

- Accept and display vital readings outside the monitoring schedule window. The dashboard derives EXPIRED from the plan dates without automatically persisting COMPLETED.
- Incoming abnormal readings should remain eligible for applicable clinical alert rules after the schedule end date. The current evaluator selects enabled rules on stored ACTIVE plans without an end-date filter; COMPLETED or CANCELLED plans do not contribute rules. No fallback rule mechanism or automatic status transition is added in this checkpoint.
- Intended behavior: scheduled obligations and adherence are bounded by the monitoring period; overdue occurrences created within the valid period may still be processed. Schedule visibility, occurrence handling and the dedicated post-end-date alert workflow need targeted runtime verification.
- The integration run logged `REVIEW: expired plan endpoint returns 200`; this is not a failed assertion. The endpoint contract and stored versus effective status remain review items. No functional changes were made to resolve them.
- See [integration results](../tests/INTEGRATION_README.md). Real email/SMS delivery, frontend integration and hosting are not verified by the 16 passing groups.


## Clinical portal integration (December 7, 2026)

- Dedicated clinician portal pages implemented.
- Existing authentication and RLS policies reused.
- Assigned patient records, vitals, devices and monitoring integrated.
- Alert rule creation and updates supported.
- Reviews, notes, follow-ups and notifications integrated.
- Follow-up update validation strengthened.
- COMPLETED and CANCELLED follow-ups are terminal states.
- Patient follow-ups remain read-only.
- No new database tables or schema migrations introduced.

### Team integration requirements

- Review shared routing and API changes.
- Confirm terminal-state and inactive-plan editing policies.
- Preserve existing authentication and database access controls.
- Run combined regression after branch integration.
- Coordinate deployment collectively.
- Do not transfer local test mutations to shared databases.
