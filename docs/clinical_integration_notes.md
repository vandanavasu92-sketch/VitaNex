# Clinical workflow integration notes

- API router registration is included in `backend/main.py`.
- The alert evaluator uses an in-memory cursor without durable checkpoint storage.
- Background notification dispatch currently marks rows SENT; an external email/SMS transport is not implemented.
- The clinical portal is integrated into the existing React application through frontend/App.jsx.
- Worker access to upstream source tables must be provisioned by the database owner using least privilege.
- Demo data SQL requires upstream demo patients, plans, schedules, and valid readings. Use a disposable database only.

## Historical monitoring expiry decision (December 3, 2026)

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

### Historical team integration requirements (December 7)

- Review shared routing and API changes.
- Confirm terminal-state and inactive-plan editing policies.
- Preserve existing authentication and database access controls.
- Run combined regression after branch integration.
- Coordinate deployment collectively.
- Do not transfer local test mutations to shared databases.

## Final clinical integration checkpoint (December 9, 2026)

The clinical portal is integrated into main. The December 7 combined regression is documented in [integration results](../tests/INTEGRATION_README.md); the earlier requirements above are retained as historical integration safeguards, not a list of unimplemented screens.

| Change | Implementation and rationale |
|---|---|
| Patient record | Four independently expandable sections keep the profile visible and reduce initial information density. Existing device, monitoring, vital and clinical-history components are retained. |
| Vital trends | Chart-only null points interrupt lines across gaps greater than seven days. This is a visualization convention, not a clinical threshold or schedule-based missing-reading rule. Stored measurements are unchanged. |
| Placeholder removal | Obsolete pending device and monitoring API messages were removed; existing integrated components remain. |
| Clinical Overview | Only the first two priority alerts are displayed, preserving existing ordering and full-queue navigation. The existing grid aligns the cards. |

Patient record changes were merged through PR #27 (`222fcfb`). The supplied dashboard and patient-record screenshots show the revised layouts. Documentation commit `6f4eb45` includes the updated [clinical guide](clinical_guide.md) and [illustrated guide](clinician_user_guide.pdf). No database or backend changes are required for these frontend fixes.

### Clinical QA checkpoint — December 9, 2026

All eight assigned clinical QA categories were reported passing by the clinician tester: alert lifecycle; reviews and notes; follow-up management; monitoring plans and schedules; invalid input and device compatibility; notification filtering and read status; role-based access; and regression. No functional bugs were reported. The local automated regression output records 243 passing tests, 264 passing subtests, 11 passing Wellness tests and a successful production build. See [clinical runbook](clinical_runbook.md#december-9-2026--clinical-qa-results) for the command, results and limitations.

### Historical release boundaries — December 9, 2026

The live URL is https://vitanex-h2ze.onrender.com. Live clinician navigation was reported successful; the precise revision and environment for the manual mutation and negative tests were not recorded. Final regression following the teammate's consolidated deployment fixes, both demo logins and hosted worker scheduling remain to be confirmed. Further mutation and invalid-request tests must use an isolated synthetic database. The standalone monitoring expiry worker script was excluded from the latest pytest run. The December 3 decision describes the historical worker path. The final patient API evaluator selects enabled rules only when the reading's UTC date falls inside a stored ACTIVE plan. External email/SMS delivery and durable worker checkpointing remain future improvements. The non-blocking frontend bundle-size warning is retained as an optimization opportunity. Keep historical benchmark and test results tied to their original environments and revisions.

## Final patient evaluation release — December 11, 2026

Production uses the shared API connection with a SET-only evaluator role. Eligible patient API readings enqueue a durable job and receive a targeted evaluation after commit. See the [clinical runbook](clinical_runbook.md#automatic-evaluation-of-patient-api-submissions) for scope, retries and retirement of the previous login, and the [release verification](patient_portal_verification.md#measurement-validation-release--december-11-2026) for the dated production evidence.
