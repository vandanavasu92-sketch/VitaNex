# VitaNex Phase 2 — Synthetic data generation and loading

## What the pipeline does

The pipeline uses the existing deterministic Python generators and PostgreSQL CSV loader. It creates synthetic data only; it does not use real patient information.

1. `data/generators/core_data.py` creates clinicians, patients, accounts, devices, and device status events.
2. `data/generators/generate_dataset.py` reuses `data/generators/monitoring_data.py` to create monitoring plans, schedules, vital readings, detail records, reading contexts, and scheduled occurrences. It streams records to CSV rather than keeping the full dataset in memory.
3. `data/loaders/load_demo_data.sql` loads the core and monitoring CSVs into a fresh schema in foreign-key order.
4. `data/generators/clinical_demo_data.sql` adds alert rules, alerts, evidence, status history, reviews, notes, follow-ups, and notifications using the already-loaded patient and reading records.
5. `tests/database/phase2_synthetic_data_validation.sql` checks expected counts and important cross-table relationships.

The random seed is fixed in the existing generators, so repeated generation produces reproducible data. The CSV output is written to the existing project's ignored `data/generated/` output path. Expect approximately 291 MB of CSV data for the configured dataset.

## Safe database setup

Use a new, disposable database. Do not use a database containing existing team data. The setup script refuses to continue if the requested database name already exists and never drops or truncates a database.

Use the [verified PostgreSQL 18.7 setup](../README.md#reproduce-locally) with a new loopback-only container and volume. The loader requires the local database administrator to create the database, install the schema and provision its roles. From the repository root, with the virtual environment active and runtime dependencies installed:

```bash
python setup_demo_database.py --container vitanex_pg18 --database vitanex_pg18_demo
```

If `vitanex_pg18_demo` already exists, choose another unused name, for example `vitanex_pg18_demo_2`. Do not delete an existing database just to reuse its name.

The loader creates a fresh database, applies the final ordered setup, generates and loads the core dataset, loads clinical workflow demo records, and runs the validation SQL. It preserves generated CSVs in `data/generated/`. Upgrade an existing database by applying its missing reviewed migrations in order using the appropriate owner roles.

## Expected dataset sizes

| Data group | Expected rows |
|---|---:|
| Clinicians / patients / accounts | 60 / 3,000 / 3,060 |
| Devices / device events | 7,200 / 14,400 |
| Monitoring plans / schedules | 3,000 / 23,450 |
| Vital readings | 1,175,055 |
| Reading detail rows (BP / steps / sleep) | 106,020 / 53,010 / 44,175 |
| Reading contexts | 945,345 |
| Scheduled reading occurrences | 1,236,900 |
| Alert rules / alerts / evidence | 7,200 rules. Alerts and evidence depend on qualifying readings. |
| Alert status history | Depends on generated alerts. |
| Reviews / notes / follow-ups | Up to 1,200 / 900 / 1,200 |
| Notifications | Depends on generated alerts, follow-ups and linked pending occurrences. |

The core dataset uses configured counts. The clinical seed keeps the existing caps and generates clinical events from qualifying evidence and scheduled occurrences. See [the synthetic-data review](patient_portal_review.md).

## Connect and inspect

```bash
docker exec -it vitanex_pg18 psql -U postgres -d vitanex_pg18_demo
```

Inside `psql`:

```sql
SELECT 'patient' AS table_name, COUNT(*) FROM patient
UNION ALL SELECT 'vital_reading', COUNT(*) FROM vital_reading
UNION ALL SELECT 'alert', COUNT(*) FROM alert
UNION ALL SELECT 'notification', COUNT(*) FROM notification;
```

Exit with `\\q`.

## Important safeguards

- Do not run `load_demo_data.sql` or `clinical_demo_data.sql` against a populated/shared database. The loaders intentionally reject duplicate data.
- Do not reset identity sequences or manually rewrite clinician IDs. The generated data and loader are designed for a newly initialized database.
- Do not run the full dataset generator for every unit test. Generate and load once, then reuse the demo database for read-only verification and application tests.
- Keep `data/generated/` out of source control; it is already listed in `.gitignore`.

## Synthetic identity generation

Patient and clinician identities are generated using Faker
37.12.0 with independent deterministic random seeds.

The identity generator uses multiple locales to produce diverse
fictional first and last names. Locale weights are illustrative
and are not intended to represent actual population demographics.

Email addresses follow the convention
`firstname.lastname@vitanex.example`.

Names are normalized to lowercase ASCII email components.
When an email already exists, a numeric suffix is appended
until a unique address is obtained. Uniqueness is enforced
across both patient and clinician profiles.

The reserved `.example` domain identifies these addresses
as fictional and non-deliverable.

Each user account reuses its corresponding profile email.
Bulk synthetic account logins remain disabled by default.
Selected demonstration accounts can be enabled using
`scripts/setup_clinical_demo_accounts.py`.

Synthetic identity generation is independent of patient
registration. Newly registered patients continue to provide
their own email addresses and passwords.

### Identity verification results

Local verification on December 7, 2026:

| Metric | Result |
|---|---:|
| Synthetic patients | 3,000 |
| Synthetic clinicians | 60 |
| User accounts | 3,060 |
| Globally unique email addresses | 3,060 |
| Distinct full names | 3,022 |
| Unchanged non-identity CSV files | 10 of 10 |

Patient and clinician IDs, dates of birth, clinician assignments,
device records and account relationships were verified against
the original generated dataset.

Only clinician.csv, patient.csv and user_account.csv were
regenerated. SHA-256 checksums confirmed that all ten remaining
CSV files were unchanged.

Full database loading was completed successfully on December 7,
2026, using the updated schema in vitanex_monitoring_validation.
PostgreSQL verification confirmed 3,060 unique profile emails,
3,060 unique account emails, zero profile-account email mismatches
and 3,060 disabled synthetic account logins.

All synthetic data count and relationship checks passed.
The database contains 3,652,304 records across 22 tables,
including 1,175,055 primary vital readings.

The combined core, monitoring and clinical SQL loading duration
was 51.729 seconds. The final database size was 636 MB.
Detailed results are recorded in data_loading_metrics.md.

Demonstration account activation and login verification are
performed separately.

### Automated identity tests

Run from the repository root:

    python -m unittest discover -s tests/data -p "test_*.py" -v
