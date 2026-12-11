# Patient portal verification and synthetic-data review

## Add Reading and patient messages

Add Reading requests the selected vital type with `valid_only=true&limit=5`. The API filters invalid and future readings before limiting. The chart uses the canonical unit, both blood pressure components, step aggregates and sleep session duration. Continuous numeric readings connect across gaps of up to seven days. Blood pressure has two series, and same-day readings show times. Steps, sleep and categorical glucose keep their measurement-specific displays.

Patient notification lists derive context from accessible linked follow-ups, occurrences and alerts. Titles, IDs, priority, read state and timestamps are retained. A linked follow-up supplies its type and due date. A linked occurrence supplies the measurement and due time. A linked clinical alert supplies the vital name, with evidence and internal rules kept private. The legacy generator created 4,200 unlinked reminders by cycling through 3,000 patients. That produced 1,200 repeated placeholder groups with no actual scheduled event to disambiguate. The revised seed creates reminders only for linked upcoming occurrences. Existing unlinked rows keep their original text and identity.

The exact legacy demo follow-up placeholder receives type-specific display text in the patient API. Authored descriptions pass through unchanged. New demo seeds store the type-specific descriptions directly. No backfill or metadata update is needed to improve the display of existing follow-ups.

## Alert evidence and review

The original seed chose the earliest valid reading for each rule and labeled it threshold evidence without evaluating either limit. The revised seed requires strict inequality against the configured threshold, the configured BP component, matching context when applicable, and a usable numeric value. Supporting readings must qualify independently. Severity comes from the rule. The alert engine continues to evaluate threshold, trend, persistence and baseline rules as configured.

A read-only scan of the local CSV snapshot found **1,426** qualifying rule/patient pairs among the 7,200 seeded rules and **710** pairs with two qualifying readings. The old 3,000-alert and 4,800-evidence counts were therefore incompatible with the supplied snapshot and its current threshold configuration. Treat clinical record totals as data-dependent, subject to the existing caps. The core historical CSVs need no regeneration.

The five reported values are inside the corresponding **seeded** threshold ranges. This comparison establishes the seed bug and provides a targeted hypothesis, since live rules can be edited and the evidence can have a different rule or context. Current deployed rows require the scoped report before a remediation decision.

| Reported alert | Reported evidence | Seed interval for the indicated measurement |
| --- | --- | --- |
| 2523 | SpO₂ 99% | 90–100% |
| 1395 | Respiratory rate 16.88 breaths/min | 8–30 breaths/min |
| 2279 | Respiratory rate 12.66 breaths/min | 8–30 breaths/min |
| 952 | Heart rate 71.42 bpm | 45–120 bpm |
| 641 | Systolic BP 90 mmHg | 55–180 mmHg for the seeded systolic threshold |

The production operator reported that the five IDs above had eight evidence rows within their current limits, with matching source values and contexts. These results are current-rule comparisons. The comprehensive audit below records whether the historical evidence supports each alert.

### Verified production audit on December 9, 2026

The comprehensive read-only audit examined **3,000 alerts** and **4,800 evidence records**.

| Classification | Alerts |
| --- | ---: |
| Fully unsupported | 2,971 |
| Partially supported | 21 |
| Valid | 8 |

Historical correction is deferred pending approval and further validation because complete rule revision history is unavailable. No historical alerts or notifications have been modified.

### Reproducing the read-only audit

An authorized operator can obtain a repeatable-read, read-only report on the approved target. Set the verified connection parameters outside source control. Use a role authorized to inspect these records. This command defaults to every alert with identifiable synthetic provenance.

```bash
psql -X -v ON_ERROR_STOP=1 -f database/audits/synthetic_alert_review.sql
```

Add `-v alert_ids=641,952,1395,2279,2523` to restrict the report and see any missing IDs. The default scope uses demo evidence and history markers, seeded note metadata, and simulator reading provenance when the caller can read it. Check the scope row for provenance availability. Imported synthetic records without those markers require an explicit ID review. Patient assignment alone does not establish provenance.

The audit reports evidence and exact linked IDs for history, reviews, notes, follow-ups, and direct or linked follow-up notifications. It groups results by severity, status, vital type, patient ID, and rule type. Repetitive unlinked notifications have a separate census with the exact template signature, IDs and state counts. A template match is a review lead.

The report uses four alert classifications:

- **Valid** means every evidence row supports the alert against the retained historical basis.
- **Partially supported** means at least one evidence row supports the alert and at least one is contradicted by its historical basis. Manual evidence issues remain visible.
- **Fully unsupported** means every evidence row contradicts its historical basis.
- **Manual review** covers missing provenance or evidence, ambiguous snapshots, and unresolved discrepancies in source values or context.

The old and revised seed use the same context-free threshold configuration. The audit reconstructs those limits only for rows with the exact seed acknowledgement, evidence markers and compatible reading/rule links. Runtime threshold evidence uses captured limits. Historical trend and persistence checks evaluate the captured sequence, direction, threshold and count. Baseline checks compare the retained direction, observed value and percentage against the stored baseline and threshold, allowing for rounding. The audit shows the current threshold and context separately. The database has no full rule revision history, and runtime snapshots lack the original context filter and full sampling/window metadata. Contradicted or incomplete contextual information requires manual review. The report does not replay original ingestion order or infer historical eligibility from a rule's current enabled state.

**Proposed correction after separate approval:** Review the exact output IDs and immutable copies of the audit inputs. Have the assigned clinician verify provenance, historical support and dependencies before approving an open fully unsupported alert for resolution. Preserve partially supported or uncertain alerts and leave authored reviews, notes, evidence, follow-ups and notification states intact. The supported API advances `NEW → ACKNOWLEDGED → IN_REVIEW → RESOLVED` one step at a time. A separately reviewed transactional repair should lock only approved IDs, recheck the reviewed evidence and status, append only the required transitions with an explicit reason, and skip already resolved rows. Before commit, roll back on a mismatch. After commit, retain the history and route any correction to the clinical team. Do not delete alerts or repetitive reminders.

**Demonstration and storage:** The audit is read-only and adds no persistent database rows. Correction is not required to deploy the application fixes. For the demonstration, verify the specific alerts to be presented and avoid presenting an unreviewed synthetic alert as clinically supported. Each approved resolution adds one to three history entries and updates the associated alert row through the existing trigger. With a conservative **2 KiB per transition** allowance for row versions, history, and indexes, 100 alerts needing one transition would budget approximately **0.205 decimal MB**. Multiply the audit's candidate transition count by 2,048 for an upper planning estimate of that candidate list. Actual table growth and provider accounting can differ. Repetitive unlinked notifications require no correction for the demonstration.

## Simulated device synchronization

### Verified production status on December 9, 2026

- `simulated_device_sync.sql` was successfully applied to Neon production. The applied migration SHA-256 was `0d9a3d50b08a8eefee34dacceeb294103a3eff8b510f197fe52b714286e13d07`.
- Post-migration verification confirmed **22 public tables, 52 indexes, 35 triggers, and 44 RLS policies**.
- The new function is owned by `vitanex_owner`, uses `SECURITY DEFINER` with `search_path` set to `pg_catalog, pg_temp`, and grants no execution privilege to `PUBLIC`. The new trigger is enabled.
- This checkpoint did not verify new synchronization events in production. Existing device synchronization history was not retrospectively modified.

On December 11, the [measurement release smoke check](patient_portal_verification.md#production-snapshot--december-11-2026-2227-utc) verified a simulated smartwatch submission and its evaluation outcome. The release report did not inspect the synchronization event or device timestamp for that reading.

### Installation on another approved target

Apply only the additive migration on an approved existing database where it is absent, using a table-owner session. The existing Neon production installation is complete.

```bash
psql -X -v ON_ERROR_STOP=1 -f database/migrations/simulated_device_sync.sql
```

The migration uses the existing device event trigger to update `last_sync_at` from a `SYNC_SUCCESS` at actual ingestion time. A guarded trigger accepts only valid DEVICE readings from the existing patient and simulation ingestion roles and verifies ownership, compatibility and an eligible status. It coalesces successful ingestion to one history event per device per transaction. Failed transactions roll back both readings and events, and a simulator slot duplicate does not insert a reading or a new event. Manual readings and historical imports do not synchronize devices. A successful synthetic transmission does not clear LOW_BATTERY. Existing patient submissions for disconnected devices can still save an entered reading without a sync event or reconnect.

The repository has no backend timeout transition. The patient device card shows **Sync overdue** for connected or low-battery devices whose last known sync exceeds the timeout. The simulator can still refresh an eligible stale device. One fixture event measured **133 bytes before indexes**. The storage check reserves **2,048 bytes per distinct device** proposed for synchronization for the history row, indexes and device update. For example, 48 distinct devices add a conservative **0.0983 decimal MB** to the estimate. The migration creates no events for prior readings.

To roll back the schema change, an authorized operator can remove the new trigger first, then its function in a single transaction. Existing sync events remain in the history. No RBAC, RLS or direct table grants change.

```sql
BEGIN;
DROP TRIGGER trg_record_simulated_sync ON public.vital_reading;
DROP FUNCTION public.vitanex_record_simulated_sync();
COMMIT;
```
