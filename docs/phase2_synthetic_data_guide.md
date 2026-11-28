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

From the VitaNex repository root, with the virtual environment active and Docker running:

```bash
python -m pip install -r requirements.txt
python setup_demo_database.py --container vitanex_postgres --database vitanex_phase2_demo
```

If `vitanex_phase2_demo` already exists, choose another unused name, for example `vitanex_phase2_demo_2`. Do not delete an existing database just to reuse its name.

The script creates a fresh database, applies the schema, generates and loads the core dataset, loads clinical workflow demo records, and runs the validation SQL. It preserves the generated CSVs in `data/generated/`.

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
| Alert rules / alerts / evidence | 7,200 / 3,000 / 4,800 |
| Alert status history | 6,720 |
| Reviews / notes / follow-ups | 1,200 / 900 / 1,200 |
| Notifications | 12,600 |

These are configured expected counts. The validation SQL must pass in the user's database before reporting the data load as complete.

## Connect and inspect

```bash
docker exec -it vitanex_postgres psql -U postgres -d vitanex_phase2_demo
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
