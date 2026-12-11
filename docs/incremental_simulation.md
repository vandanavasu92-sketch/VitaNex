# Incremental synthetic data simulation

The database requires explicit approval in `simulation.approved_patient` and limits that approval to patient 274 or patients currently assigned to clinician 34. Registration and assignment alone confer no eligibility. Reassigning an approved patient other than 274 away from clinician 34 removes them from scope on subsequent runs. The job requires an active plan whose UTC dates include the execution date and an active schedule. Schedule slots also respect plan start and end dates. Device slots require the schedule's owned, compatible device in CONNECTED or LOW_BATTERY status. On databases with the simulated-device sync migration, accepted DEVICE readings update last sync at ingestion and record at most one event per device per transaction.

## Historical production preflight — December 9, 2026

- The supervised initial refresh completed successfully. The production vital reading count increased from **1,175,056** to **1,179,518**, an increase of **4,462** readings.
- The approved production allowlist contains **50 synthetic patients** assigned to Vincent Jones, including Amy Powell.
- At the December 9 preflight, the production execution switch was disabled and no scheduled workflow was active. Scheduled activation requires a separate approval.
- The production storage guard warns at **800 MB** and stops at **850 MB**. The revised production expiration is **December 25, 2026**, inclusive in UTC.

## Production activation and operating limits

The GitHub-hosted read-only preview succeeded before activation on December 9, 2026. The operator then enabled the database switch and set the repository mode to `write`. The first expected scheduled event on December 10 had no recorded run, so the operator completed a supervised incremental batch. Later production verification identified scheduled simulator provenance. These are release observations. Check the switch, checkpoint and GitHub mode before operational changes.

The workflow requests runs at 11:47 and 23:47 UTC on December 1–25. It checks the release year and stops after December 25, 2026 inclusive UTC. Manual workflow dispatch always previews. Scheduled production mode uses SQL database size and projected growth, while supervised mode also requires a fresh operator-observed Neon project storage sample. Continue to monitor total project storage separately.

## Execution windows

- **Initial refresh** covers the seven days preceding the database execution timestamp. It uses current schedules as measurement templates, including for dates before those schedules took effect. Occurrences always observe the real schedule `effective_from`. Initial readings contribute to trend history and skip actionable alert evaluation.
- **Recurring job** uses the prior committed endpoint, with a first-run lookback of one interval and a maximum catch-up of two intervals. The default interval is 12 hours. A successful initial refresh seeds the recurring endpoint if one has yet to be set. The recurring job reports when it skips downtime older than the catch-up limit. Two intervals are capped at 24 hours, even if a manually configured interval is longer than 12 hours.
- Both windows are half-open and in UTC. Daily and specific-day schedules use the configured UTC time and ISO weekdays (Monday = 1). Interval schedules retain the plan-start anchor. The simulator records measurements at their due time and captures the actual ingestion time from PostgreSQL.

The generator uses the existing numeric, blood pressure, steps, sleep and context generators and validates payloads with the API's measurement schema. A valid existing reading with the expected source and device can satisfy a slot. Interval generation reserves readings recorded before the next interval slot for the earlier slot. The database checks for a suitable reading again immediately before insertion. Application submissions can still arrive independently after that check.

## Occurrences, alerts and notifications

The occurrence worker's slot calculator supplies eligible due times. The database matches the bounded set in due-time order, preserves source and device snapshots, and allows each reading to match at most one occurrence. It considers pending or missed occurrences whose due time or grace period overlaps the current window, with a seven-day evaluation bound and the schedule's actual effective boundary. Overlapping schedules can compete for a reading. The earliest eligible occurrence takes it.

A valid reading recorded within the grace window can complete or reconcile an occurrence even if PostgreSQL received the reading after grace. This follows the existing worker's receipt cutoff of evaluation time. The job evaluates status after it has inserted the entire measurement batch. It can mark an overdue occurrence missed when no eligible reading matches it.

Only newly inserted recurring clinical readings within the latest configured interval trigger rule evaluation. Older catch-up readings contribute to trends. The existing alert evaluator reads scoped history for trend, persistence and baseline calculations, including ordinary application-entered readings as context. Only the newly inserted synthetic reading can trigger an alert, and only an enabled rule for its eligible plan and vital type can write evidence. Existing active alerts can be refreshed. The job enforces the existing alert, evidence and notification uniqueness constraints.

The job generates clinical-alert inbox notifications and publishes the IDs returned by its own inserts. Previously pending notifications stay under their existing worker. The simulator does not generate upcoming-reading reminders, missed-reading reminders, follow-up reminders, alert escalations or email. Occurrence-linked upcoming reminders are a separate enhancement. This avoids notifications caused by gaps in synthetic ingestion. The existing workers retain those workflows. Application-entered readings are not sent through the simulator's clinical alert evaluator.

## Provenance, transactions and security

The additive migration creates `simulation.reading_origin`, keyed by schedule and due time, with a unique reference to the generated reading. An entry identifies a reading created by this pipeline, records the inserting transaction, and distinguishes recurring from initial history. The MANUAL and DEVICE source fields describe the measurement's ingestion semantics and device association. A synthetic reading can use either source, and an ordinary reading can use either source. Legacy synthetic data predates this provenance table, so absence of a row cannot establish that a reading is real. Provenance uses its own table and leaves the existing `vital_reading` schema, measurement contexts and frontend intact.

A transaction holds the simulator advisory lock `(72631, 3)` before the existing monitoring lifecycle lock `(72631, 2)`. Measurement and occurrence writes additionally take shared locks on the affected patient rows, and device writes lock and recheck the current device row. Readings, detail records, contexts, provenance, alerts, inbox changes, occurrence changes and the checkpoint commit together. An interrupted transaction rolls back as a unit. If a client loses the commit response, the checkpoint and provenance distinguish work that committed on retry.

A deployment operator applies [the migration](../database/migrations/incremental_simulation.sql) as the application table owner and provisions a dedicated login with `NOINHERIT` and membership in `vitanex_simulation` only. The migration creates an empty allowlist and disables database writes by default. The runtime role can inspect the execution switch and has scoped reads and execution rights on specific database functions. It has no privileges to manage the allowlist, set the switch, write directly to application tables or bypass RLS. The approval and current-assignment check applies to scoped readings, schedules, rules, occurrences and patient-level writes. Each privileged write function checks the switch under the simulation lock. Policy changes acquire the same lock and take effect after any running batch commits or rolls back. Only a synthetic reading inserted in the same transaction can publish an alert.

## Storage and limits

The SQL storage provider uses `pg_database_size(current_database())` and a database measurement timestamp. It checks both current and projected usage in decimal MB (1 MB = 1,000,000 bytes). Missing, invalid or stale data blocks writes. The guard warns at 800 MB and stops at 850 MB by default. The estimate includes 2,048 bytes per proposed reading, 1,024 bytes per potentially affected occurrence, 16,384 bytes per potential rule evaluation, 2,048 bytes per distinct device with proposed readings, and 256,000 bytes of allocation headroom. The fixed per-run limits are 6,000 reading slots, 6,000 rule evaluations and 12,000 occurrence evaluations. Batch processing also uses database timeouts. Concurrent application writes can consume storage after the check.

The supplied audit frequencies imply an upper bound of 4,746 measurement slots in seven days before checking plan dates, configured weekdays, existing readings and devices. At one occurrence per slot and no initial clinical evaluation, the guard would budget up to **14.84 MB** for that initial batch. The actual preflight will use the selected slots. Recurring clinical growth depends on the number of applicable rules. In the 219-reading allowlist test fixture, the provenance table and its indexes grew by **57,344 bytes**, about 262 bytes per reading including page allocation. The whole small database grew by **442,368 bytes**, including other test fixture changes. These measurements describe the local fixture.

Neon documents branch logical-size limits separately from project storage and consumption metrics. Each supervised production batch checks both the SQL database size and an operator-verified project dashboard measurement. It applies the same projected batch growth to each measurement, warns if either reaches 800 MB and suspends if either reaches 850 MB. Production settings can lower these thresholds. Either check can independently suspend the run. Approved scheduled execution uses only the SQL database size and its conservative growth projection. This covers the selected database and leaves total Neon project storage outside the automated guard. The previously observed 773 MB and 14.84 MB estimate imply a projected 787.84 MB, but the invocation needs a fresh measurement and computes its own batch estimate. Compute hours and branch counts are not storage inputs. [Neon storage accounting](https://neon.com/blog/new-usage-based-pricing) · [Neon quota scopes and consumption metrics](https://neon.com/platforms)

## Configuration and commands

Supply these variables through a shell or scheduler secret store. The CLI does not load application environment files.

| Variable | Default or required value |
| --- | --- |
| `SIMULATION_ENABLED` | `false`. Both this setting and the database execution switch must be enabled for writes. |
| `SIMULATION_INTERVAL_HOURS` | `12`. Accepts 1–24 hours. |
| `SIMULATION_END_DATE` | Required for writes. Inclusive UTC date in `YYYY-MM-DD` format. |
| `SIMULATION_STORAGE_WARNING_MB` | `800`. |
| `SIMULATION_STORAGE_STOP_MB` | `850`. Must be greater than the warning threshold. |
| `SIMULATION_TARGET` | `local`. The `production` target supports supervised execution and the explicit `scheduled-incremental` mode. Supervised `incremental` requires an interactive terminal on standard input. |
| `SIMULATION_DB_HOST` | `127.0.0.1`. Also accepts `::1`. Use a direct local database. |
| `SIMULATION_DB_PORT` | `5432`. |
| `SIMULATION_DB_NAME` | Local database name. |
| `SIMULATION_DB_USER` | Dedicated simulation login. |
| `SIMULATION_DB_PASSWORD` | Credential for that login. |

For a new database, the standard setup includes the migration. For an existing approved database without this migration, review and apply it once. The retained fixtures that ran the earlier revision are test archives. On a new target, leave the allowlist empty pending review. The deployment operator must independently verify each proposed patient ID as synthetic before adding it to `simulation.approved_patient` and keep an approval record outside the simulator. The runtime login cannot perform enrollment.

Review the dry-run before enabling writes. Dry-runs are read-only and report the database switch state. The authorized operator can enable an approved local database with `UPDATE simulation.execution_control SET enabled = true WHERE singleton;` and disable it with the same statement using `false`. Remove approval with a targeted `DELETE FROM simulation.approved_patient WHERE patient_id = …`. Disabling or revoking approval affects subsequent runs. It leaves prior synthetic provenance and clinical records available for audit.

```bash
# Preview either window.
.venv/bin/python -m backend.services.simulation initial-refresh --dry-run
.venv/bin/python -m backend.services.simulation incremental --dry-run

# Write one initial refresh, then run the incremental job separately.
SIMULATION_ENABLED=true .venv/bin/python -m backend.services.simulation initial-refresh
SIMULATION_ENABLED=true .venv/bin/python -m backend.services.simulation incremental
```

The scheduled workflow runs at **11:47 and 23:47 UTC** during the authorized December window. The scheduler is off until the repository mode variable is set, and the database write switch must be approved separately. Each invocation emits a JSON summary with UTC times, eligibility and processing counts, storage and status. Exit 0 means success or an expected no-op such as disabled, expired or overlapping. Exit 3 means suspended by a safeguard or changing eligibility. Exit 1 means a configuration or runtime error. Exit 2 is CLI usage error and exit 130 is interruption.

## Supervised initial refresh for a new deployment

Use this procedure to reproduce the initial refresh on a newly approved target. The existing Neon production refresh is already complete. Its checkpoint prevents a second initial refresh. The new-target migration defaults the write switch to disabled.

The manual cloud job requires `--supervised` for preview and execution. Manual cloud incremental commands without supervision suspend before connecting, including dry runs. An incremental CLI invocation also requires an interactive terminal on standard input. The production date may be shortened and cannot extend beyond December 25, 2026 UTC. The job connects to the explicitly configured direct Neon hostname and database with `sslmode=verify-full`, a trusted CA source and `channel_binding=require`. It uses the login `vitanex_simulation_login` and verifies that the login can assume the restricted role without inheriting or administering it. Use a libpq build supporting the connection options below. [PostgreSQL TLS and channel binding settings](https://www.postgresql.org/docs/18/libpq-connect.html)

1. As the authorized migration operator, verify the production project, branch, direct hostname and database. Apply only the additive migration once on an approved existing database. In the example, set `PGHOST`, `PGDATABASE` and `PGUSER` explicitly in the operator shell and use a trusted root store or an absolute trusted CA bundle path.

   ```bash
   export PGSSLMODE=verify-full PGSSLROOTCERT=system PGCHANNELBINDING=require
   psql -X -W -v ON_ERROR_STOP=1 -f database/migrations/incremental_simulation.sql
   ```

2. Provision the dedicated login through SQL using `ALTER ROLE … PASSWORD`. Generate and store a strong dedicated credential in the approved secret manager. Disable shell command history and tracing before opening a dedicated `psql` session with its history file set to `/dev/null`.

   ```bash
   set +o history
   set +x
   psql -X -W -v ON_ERROR_STOP=1 -v HISTFILE=/dev/null
   ```

   Use a private session with terminal recording and scrollback capture disabled. The password appears in the SQL statement, so history settings alone do not protect it from terminal capture or client, proxy, server, or audit SQL logging. Confirm that the approved provisioning path protects or redacts credential-bearing statements before entering the real secret. Keep the real credential out of command arguments, scripts, source control, and records of the session. The SQL below uses a placeholder.

   ```sql
   CREATE ROLE vitanex_simulation_login
       NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
   ALTER ROLE vitanex_simulation_login LOGIN PASSWORD '<DEDICATED_SIMULATION_PASSWORD>';
   GRANT vitanex_simulation TO vitanex_simulation_login
       WITH INHERIT FALSE, SET TRUE, ADMIN FALSE;
   SELECT format('GRANT CONNECT ON DATABASE %I TO vitanex_simulation_login, vitanex_simulation',
                 current_database())
   \gexec
   ```

3. Independently verify each synthetic patient ID before enrolling it. Repeat this operator command for each approved ID. Keep the database switch disabled while reviewing the dry run.

   ```sql
   \prompt 'Verified synthetic patient ID: ' approved_id
   INSERT INTO simulation.approved_patient (patient_id)
   VALUES (:'approved_id'::bigint) ON CONFLICT DO NOTHING;
   ```

4. Use a separate shell for the simulation login. Set the approved UTC end date in `YYYY-MM-DD` format. The revised production release uses `2026-12-25`. Use the migration operator's verified direct hostname and database. By default the client uses the trusted system CA roots. Set `SIMULATION_PRODUCTION_SSL_ROOT_CERT` to an absolute trusted CA bundle path if the client requires one.

   ```bash
   export SIMULATION_TARGET=production
   export SIMULATION_PRODUCTION_DB_USER=vitanex_simulation_login
   read -r -p 'Verified direct Neon hostname: ' SIMULATION_PRODUCTION_DB_HOST
   read -r -p 'Verified database name: ' SIMULATION_PRODUCTION_DB_NAME
   read -r -p 'Approved UTC end date: ' SIMULATION_END_DATE
   read -r -s -p 'Simulation login password: ' SIMULATION_PRODUCTION_DB_PASSWORD
   printf '\n'
   export SIMULATION_PRODUCTION_DB_HOST SIMULATION_PRODUCTION_DB_NAME
   export SIMULATION_END_DATE SIMULATION_PRODUCTION_DB_PASSWORD
   ```

5. Refresh the correct project's dashboard and supply the displayed storage in decimal MB and its actual observation time with a timezone. The CLI accepts a sample at most two minutes old, rejects future timestamps, and rechecks freshness after planning. Refresh and re-enter both inputs separately for the preview and the write invocation.

   ```bash
   read -r -p 'Dashboard project storage in decimal MB: ' SIMULATION_PROJECT_STORAGE_MB
   read -r -p 'Observed time (YYYY-MM-DDTHH:MM:SSZ): ' SIMULATION_PROJECT_STORAGE_MEASURED_AT
   export SIMULATION_PROJECT_STORAGE_MB SIMULATION_PROJECT_STORAGE_MEASURED_AT
   .venv/bin/python -m backend.services.simulation initial-refresh --supervised --dry-run
   ```

6. Review the preview and the SQL and project projections. For the approved write window, execute `UPDATE simulation.execution_control SET enabled = true WHERE singleton;` in the operator session. Refresh and enter the storage measurement again, then run the single write invocation in the simulation shell.

   ```bash
   read -r -p 'Dashboard project storage in decimal MB: ' SIMULATION_PROJECT_STORAGE_MB
   read -r -p 'Observed time (YYYY-MM-DDTHH:MM:SSZ): ' SIMULATION_PROJECT_STORAGE_MEASURED_AT
   SIMULATION_ENABLED=true .venv/bin/python -m backend.services.simulation initial-refresh --supervised
   unset SIMULATION_PRODUCTION_DB_PASSWORD
   ```

7. In the operator session, restore the database switch with `UPDATE simulation.execution_control SET enabled = false WHERE singleton;`. Review the JSON summary and checkpoint. Keep cloud scheduling off until separate authorization for the revised SQL-only mode. Supervised execution still requires the operator measurement.

## Supervised incremental run on the existing production deployment

This procedure is for a separately approved, operator-attended batch against the existing deployment. Keep automatic execution off. Run from an interactive terminal on the reviewed revision, with command tracing disabled. Use two sessions, one for the authorized database operator and one for the restricted simulation login. Use the existing dedicated login and the approved secret manager. The application owner is only used for operator verification and switch management.

1. In the operator session, verify the exact project, branch, direct hostname and database against the approved deployment. Use the established TLS-verified `psql` connection. Check the switch and current checkpoint, and compare the scoped cohort with the approval record.

   ```sql
   BEGIN TRANSACTION READ ONLY;
   SELECT current_database(), current_user;
   SELECT enabled FROM simulation.execution_control WHERE singleton;
   SELECT initial_end, incremental_end FROM simulation.checkpoint WHERE singleton;
   SELECT count(*) AS approved_patients FROM simulation.approved_patient;
   SELECT count(*) AS in_scope_patients FROM simulation.approved_scope;
   ROLLBACK;
   ```

   Verify that the switch is disabled and that the initial refresh checkpoint is present. Investigate discrepancies before proceeding. Do not apply the initial-refresh procedure again on this deployment.

2. In the simulation terminal, use the verified direct hostname and database and the existing dedicated login. If required, set the root certificate variable to an absolute path to a trusted CA bundle.

   ```bash
   set +x
   export SIMULATION_TARGET=production SIMULATION_ENABLED=false
   export SIMULATION_PRODUCTION_DB_USER=vitanex_simulation_login
   export SIMULATION_PRODUCTION_SSL_ROOT_CERT=system
   export SIMULATION_END_DATE=2026-12-25 SIMULATION_INTERVAL_HOURS=12
   export SIMULATION_STORAGE_WARNING_MB=800 SIMULATION_STORAGE_STOP_MB=850
   read -r -p 'Verified direct Neon hostname: ' SIMULATION_PRODUCTION_DB_HOST
   read -r -p 'Verified database name: ' SIMULATION_PRODUCTION_DB_NAME
   read -r -s -p 'Dedicated simulation login password: ' SIMULATION_PRODUCTION_DB_PASSWORD
   printf '\n'
   export SIMULATION_PRODUCTION_DB_HOST SIMULATION_PRODUCTION_DB_NAME SIMULATION_PRODUCTION_DB_PASSWORD
   ```

3. Refresh the correct project's Neon dashboard. Enter its project storage in decimal MB and the actual UTC observation timestamp. Run the read-only preview with the database switch still disabled.

   ```bash
   read -r -p 'Dashboard project storage in decimal MB: ' SIMULATION_PROJECT_STORAGE_MB
   read -r -p 'Actual observation time (YYYY-MM-DDTHH:MM:SSZ): ' SIMULATION_PROJECT_STORAGE_MEASURED_AT
   export SIMULATION_PROJECT_STORAGE_MB SIMULATION_PROJECT_STORAGE_MEASURED_AT
   .venv/bin/python -m backend.services.simulation incremental --supervised --dry-run
   ```

   Require `status: success` in the JSON summary. Verify the UTC window, cohort counts, existing and proposed slots, and both SQL and project storage projections. Review any `storage_warning` before deciding whether to proceed. Exit 0 can also indicate a skipped batch. Stale, invalid and missing measurements, or a current or projected value at or above 850 MB from either source, suspend execution. The two-minute clock is checked again after planning. Check `catchup_limited` for downtime beyond the 24-hour catch-up window.

4. Only after separate approval of the preview and write window, the database operator can temporarily open the execution switch. Leave the operator session ready to close it immediately after this attempt.

   ```sql
   UPDATE simulation.execution_control SET enabled = true WHERE singleton RETURNING enabled;
   ```

   Refresh the dashboard again and enter a new measurement with its actual observation time. Run one incremental batch in the simulation terminal.

   ```bash
   read -r -p 'Refreshed project storage in decimal MB: ' SIMULATION_PROJECT_STORAGE_MB
   read -r -p 'Actual observation time (YYYY-MM-DDTHH:MM:SSZ): ' SIMULATION_PROJECT_STORAGE_MEASURED_AT
   SIMULATION_ENABLED=true .venv/bin/python -m backend.services.simulation incremental --supervised
   unset SIMULATION_PRODUCTION_DB_PASSWORD SIMULATION_PROJECT_STORAGE_MB SIMULATION_PROJECT_STORAGE_MEASURED_AT
   ```

5. Close the write window even if the run fails, is skipped, or is interrupted. In the operator session:

   ```sql
   UPDATE simulation.execution_control SET enabled = false WHERE singleton RETURNING enabled;

   BEGIN TRANSACTION READ ONLY;
   SELECT enabled FROM simulation.execution_control WHERE singleton;
   SELECT initial_end, incremental_end FROM simulation.checkpoint WHERE singleton;
   ROLLBACK;
   ```

   Expect `enabled=false`. On success, `initial_end` stays unchanged and `incremental_end` equals the JSON `window_end`. Verify the insertion, occurrence, evidence and notification counts in the summary. For additional verification against the committed batch, use the JSON UTC bounds in the same read-only operator connection:

   ```sql
   \prompt 'JSON window_start: ' start_at
   \prompt 'JSON window_end: ' end_at
   BEGIN TRANSACTION READ ONLY;
   SELECT v.source, count(*) AS synthetic_readings
   FROM simulation.reading_origin o JOIN public.vital_reading v USING (reading_id)
   WHERE o.actionable AND o.due_at >= :'start_at'::timestamptz
     AND o.due_at < :'end_at'::timestamptz
   GROUP BY v.source ORDER BY v.source;
   ROLLBACK;
   ```

   This provenance count can include earlier committed rows in the same range. If the commit response is lost, verify checkpoint and provenance with the switch closed before seeking approval for a retry. Refresh the dashboard after the run. If no fresh project measurement is available, leave the switch closed. Use the separate scheduled entry point for approved automation. Supply only a real dashboard observation for the supervised workflow.


## Scheduled incremental execution

The workflow uses the same planner, restricted writes, clinical side effects and checkpoint as manual incremental execution. Its entry point is `scheduled-incremental`, allowed only for the production target with a 12-hour interval and the GitHub Actions schedule or read-only manual dispatch context on `refs/heads/main`. Scheduled preview and writes both require an already completed initial and incremental checkpoint. The schedule can be delayed or dropped by GitHub, and incremental catch-up is capped at 24 hours. No upcoming-reading reminder generation or retention cleanup is included.

### Required production migration

While the execution switch is disabled, the authorized database owner verifies the production host and database, then applies only [the expiration migration](../database/migrations/simulation_write_expiration.sql) using the existing TLS-verified PostgreSQL 18 operator connection:

```bash
psql -X -W -v ON_ERROR_STOP=1 -f database/migrations/simulation_write_expiration.sql
```

For a Docker-based operator connection, use the same approved direct host, `sslmode=verify-full`, trusted CA bundle mounted read-only, and `channel_binding=require`. Pass the migration to `psql -f -` on standard input. Leave credentials in the existing protected input path.

The migration adds a capped `expires_at` policy defaulting to `2026-12-26 00:00:00+00`. It takes the existing simulator advisory lock before changing the execution-control table. The write gate checks the database clock after obtaining both advisory locks. It queues one deferred deadline check per write transaction, including transactions that use a privileged write function without advancing the checkpoint. A late commit through the shipped runner fails and rolls back. The application also checks UTC expiration before writing, before finishing the checkpoint and immediately before commit. The migration changes neither the switch value nor allowlist membership. Fresh database setup includes it.

Verify after migration in a read-only operator transaction:

```sql
BEGIN TRANSACTION READ ONLY;
SELECT enabled, expires_at FROM simulation.execution_control WHERE singleton;
SELECT initial_end, incremental_end FROM simulation.checkpoint WHERE singleton;
WITH expected(patient_id) AS (SELECT generate_series(34::bigint, 2974::bigint, 60::bigint))
SELECT ARRAY(SELECT patient_id FROM expected EXCEPT SELECT patient_id FROM simulation.approved_patient) AS missing,
       ARRAY(SELECT patient_id FROM simulation.approved_patient EXCEPT SELECT patient_id FROM expected) AS unexpected;
SELECT tgname, tgenabled, tgdeferrable, tginitdeferred
FROM pg_trigger WHERE tgrelid = 'simulation.execution_control'::regclass
  AND tgname = 'simulation_commit_deadline';
ROLLBACK;
```

Expect a disabled switch, a deadline of December 26 at 00:00 UTC, valid checkpoints, and an enabled initially deferred trigger. Both arrays must be empty against the independently approved 50-ID record. Report discrepancies before activation.

### GitHub Actions setup and activation

1. After release approval, put the reviewed workflow on the default branch. Keep `VITANEX_SCHEDULED_SIMULATION_MODE` unset so the job stays off. Restrict repository workflow editing to trusted maintainers and verify the owner has available GitHub-hosted runner minutes. A private GitHub Free repository uses a repository secret and cannot rely on private environment protection.
2. Set repository variable `VITANEX_SIMULATION_DB_HOST` to the independently verified direct Neon production endpoint. Set repository secret `SIMULATION_PRODUCTION_DB_PASSWORD` with only the existing dedicated `vitanex_simulation_login` password using the approved provisioning process. The workflow fixes the database to `vitanex` and never needs an owner password, API token or Render credential. The token permission is `contents: read`. Actions are pinned by SHA, checkout does not persist its token, the concurrency group keeps batches from overlapping without canceling running jobs, and the job has a ten-minute timeout.
3. After the migration and verification, use **Actions → Scheduled incremental simulation → Run workflow**, select `main`, and keep the database switch off. The manual dispatch has no inputs and always runs a read-only preview with `SIMULATION_ENABLED=false`, regardless of the repository mode. The CLI rejects any attempted production write from a manual dispatch before opening a connection. For a preview on the next timer event, set `VITANEX_SCHEDULED_SIMULATION_MODE=preview`. Verify `status: success`, `dry_run: true`, `database_execution_enabled: false`, `client_tls_verified: true`, zero write counters, and the expected UTC window, eligible counts and SQL storage projection. Compare the projected growth with the actual current database size. Review any warning before approving writes. This mode does not use a project-level storage sample.
4. After separate approval of the canary, verify the allowlist and dashboard storage again. The operator may then open the database switch and set the mode to `write`. The first scheduled batch must report a successful commit and an advanced incremental checkpoint. An unchanged checkpoint after an ambiguous failure can be investigated via the operator procedure above. Do not rerun an old workflow to replace a missed run. Use the current checkpoint and supported catch-up window.
5. Review warnings, failures, missed jobs, cohort drift and checkpoint progress. A run reaching the 850 MB SQL stop skips the batch. Continue separate dashboard checks for total Neon project storage, which can grow independently. To stop early or after the approved period, unset the workflow mode, disable the database switch as the authorized operator, and remove the Actions credential when no longer needed. The workflow and deadlines prevent scheduled production writes after December 25 even if the mode is left set.

GitHub Actions checks out and runs the simulator directly. No Render redeployment is required for this workflow or for the separately applied database migration. The client verifies the direct endpoint hostname and CA chain, requires SCRAM channel binding, and checks libpq SSL status on the same connection that runs the simulation. `pg_stat_ssl` describes the server-side connection and can report a different hop behind Neon's proxy. Keep the workflow's trusted runner CA bundle and use its sanitized JSON logs. Local tests replace the production transport with a loopback fixture. Run a read-only canary when provisioning another target or changing runner connectivity or trust configuration.


## Verification

- **Scheduled incremental** Run `.venv/bin/python tests/backend/run_scheduled_simulation_integration.py` against the existing PostgreSQL 18.7 fixture. It tests the database gate, real deferred commit rejection, SQL storage limits, scope, checkpoint, matches, evidence, inbox and device synchronization. Run the same command with `--manual-preview` to verify a real read-only transaction with the switch disabled, without applying migrations. That test substitutes only the deadline metadata when the retained fixture predates the migration.
- **Supervised incremental** Run `.venv/bin/python tests/backend/run_supervised_simulation_integration.py` against the retained local PostgreSQL 18.7 fixture. It substitutes only the local fixture login name and connector while executing the production gates and real SQL batch, and rolls back its fixture records and checkpoint.
- **Offline** 221 tests passed, including the supervised production mode, TLS connection configuration, operator measurement validation, independent SQL and project storage checks, and existing simulation and mocked API regressions. Dotenv was disabled and the run used a fixture JWT secret. The cloud tests used mocks and did not open a Neon connection.
- **PostgreSQL 14.8** The allowlist fixture on local port 55440 passed. It verified registration without approval, reassignment out of scope, the database switch at all four write entry points, dry-run with writes disabled, and enforcement against a stale transaction. It also reran the previous checks for scoped reads and writes, seven-day boundaries, all nine vital types, device skips, ordinary reading preservation, rollback and retry, overlap protection, global matching order and notification deduplication. All three fixtures were retained on local ports 55438, 55439 and 55440.
- **PostgreSQL 18.7** The official `postgres:18.7` image reported `18.7 (Debian 18.7-1.pgdg13+5)` with server version number `180007`. The complete local setup and simulation integration suite passed. The dedicated login's membership had `INHERIT FALSE`, `SET TRUE` and `ADMIN FALSE`. Checks confirmed that `SET LOCAL ROLE` entered the restricted simulation role for one transaction and that access to the API and service roles was denied. The container and database `vitanex_simulation_test_pg18` were retained on loopback port 55441. No production or benchmark database participated in testing.

With approval to create a fresh local database and pull the pinned image if absent, run the PostgreSQL 18.7 fixture using `.venv/bin/python tests/backend/run_simulation_integration.py --create --pg18`. The runner checks the container name and port before creation and refuses to reuse an existing fixture.
