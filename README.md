# VitaNex

**Team Cognix 3.0 | DBMS Course Project**

VitaNex is a remote patient-monitoring application designed to help patients record measurements and clinicians review readings, alerts, and follow-up tasks. The application uses PostgreSQL for its relational data model, with an implemented FastAPI backend and a React frontend planned for Phase 6 integration.

## Project status

- **Phase 1:** Local development environment and GitHub repository setup.
- **Phase 2:** Verified on PostgreSQL 14.8. A fresh install created all 22 tables. The clinical workflow suite passed 64 checks, and the full integration suite passed 62 checks, with zero failures in both suites.
- **Phase 3:** Synthetic monitoring data generation is available. Loading these CSVs depends on shared patient, clinician, and device data.
- **Phase 4:** Backend integration: 7/7 check groups passed on December 3, 2026.
- **Phase 5:** Functional integration: 8/8 check groups passed; notification database security: 1/1 passed. See [integration results](tests/INTEGRATION_README.md).
- **Phase 6:** Frontend implementation and integration — next. Hosted deployment and performance verification remain pending.

## Development tools

- Git and VS Code
- Docker Desktop with PostgreSQL (or an equivalent local PostgreSQL installation)
- PostgreSQL 14.8 or a compatible version
- DBeaver or a PostgreSQL query editor (optional)
- Python for the backend and Node.js for frontend development

Each member runs a **separate local PostgreSQL database**. GitHub stores the project code, not the running database or its Docker volume.

## Local environment setup

Clone the repository, start PostgreSQL, and initialize a fresh database using the setup script.

### Step 1. Install and check development tools

Install **Git**, **VS Code**, and **Docker Desktop** (Docker Desktop must be running). You may use **DBeaver** to inspect the database, but it is optional. Install Python for the backend and Node.js for frontend development.

Open **VS Code → Terminal → New Terminal** (PowerShell on Windows) and check:

```powershell
git --version
docker --version
docker ps
```

If `docker ps` fails, start Docker Desktop and check again. Team members who use PostgreSQL installed directly rather than Docker can follow equivalent `psql` steps, but the commands below assume Docker.

### Step 2. Clone the team repository

From a folder where you keep class projects:

```powershell
git clone <YOUR_TEAM_REPOSITORY_URL>
cd VitaNex
code .
```

Replace the placeholder URL with the **actual repository HTTPS/SSH URL** copied from GitHub → **Code**. If `code .` is not available, open the cloned folder manually with **VS Code → File → Open Folder**. Cloning copies the code and scripts, **not** another member's PostgreSQL database.

### Step 3. Start PostgreSQL locally

**Option A — Use an existing PostgreSQL Docker container (as on the initial development machine):**

```powershell
docker ps -a
# If your PostgreSQL container is stopped:
docker start <YOUR_CONTAINER_NAME>
docker ps
```

The original development setup uses `rutgers_postgresql` with **PostgreSQL 14.8**, mapping `localhost:5401` to PostgreSQL's container port `5432`. Your container name and host port may differ. Do not delete an existing container or its volume.

**Option B — Create a new container if you do not already have one:**

```powershell
docker volume create vitanex_pgdata
docker run -d --name vitanex_postgres -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=<CHOOSE_LOCAL_PASSWORD> -p 5401:5432 -v vitanex_pgdata:/var/lib/postgresql/data postgres:14.8
```

Replace `<CHOOSE_LOCAL_PASSWORD>` with your own **local development password** before running the command. Do not commit that password. Use another unused host port if `5401` is taken. This example initializes a fresh container with the default `postgres` database; it **does not** create the separate `vitanex` database or run the project SQL files.

### Step 4. Create the `vitanex` database once

Use **your actual container name** (shown by `docker ps`) instead of `vitanex_postgres` if different:

```powershell
docker exec -it vitanex_postgres psql -U postgres -d postgres
```

Inside the PostgreSQL (`psql`) prompt:

```sql
\l
CREATE DATABASE vitanex;
\q
```

**Only issue `CREATE DATABASE vitanex;` when `\l` confirms that it does not already exist.** For the initial development container, substitute `rutgers_postgresql` for `vitanex_postgres`.

### Step 5. Verify PostgreSQL connectivity

```powershell
docker exec vitanex_postgres psql -U postgres -d vitanex -c "SELECT current_database(), version();"
```

Expected: `current_database` is **`vitanex`**, and the version identifies PostgreSQL. The initial developer used PostgreSQL **14.8**. To view tables later:

```powershell
docker exec vitanex_postgres psql -U postgres -d vitanex -c "\dt"
```

Before the merged schema is installed, an empty table list is expected.

### Step 6. Connect from VS Code or DBeaver (optional)

Use these local connection settings, changing them to match your Docker configuration:

| Setting | Example |
| --- | --- |
| Database engine | PostgreSQL (not Microsoft SQL Server) |
| Host | `localhost` |
| Port | `5401` (host-side port in `docker ps`) |
| Database | `vitanex` |
| Username | `postgres` |
| Password | Your own local password |

Run `SELECT current_database(), version();` to verify that the query editor is connected to the correct database. The VS Code SQL **Run All** notebook button may require a SQL kernel; a kernel is **not required** to execute project scripts from the terminal.

### Step 7. Initialize the schema

Run from the VitaNex repository root in PowerShell. Set `$container` to the container name shown by `docker ps`. Run schema setup once for a fresh `vitanex` database.

```powershell
$container = "vitanex_postgres"
docker exec $container mkdir -p /tmp/vitanex-phase2
docker cp database/. "${container}:/tmp/vitanex-phase2/"
docker exec $container psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex -f /tmp/vitanex-phase2/setup_database.sql
```

If `psql` is installed locally and your container uses the example host port, you can run:

```powershell
psql -X -v ON_ERROR_STOP=1 -h localhost -p 5401 -U postgres -d vitanex -f database/setup_database.sql
```

### Step 8. Run the Phase 2 verification suites

Use a separate fresh database for each suite. The commands below use the container and setup files from Step 7. Run each command after the previous one succeeds.

**Clinical workflow suite**

```powershell
docker exec $container createdb -U postgres vitanex_test
docker exec $container psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex_test -f /tmp/vitanex-phase2/setup_database.sql
docker cp tests/database/test_clinical_workflows.sql "${container}:/tmp/test_clinical_workflows.sql"
docker exec $container psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex_test -f /tmp/test_clinical_workflows.sql
```

The verified result was **64 passed, 0 failed**. This suite leaves sample rows in its test database.

**Full integration suite**

```powershell
docker exec $container createdb -U postgres vitanex_full_test
docker exec $container psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex_full_test -f /tmp/vitanex-phase2/setup_database.sql
docker cp tests/database/phase2_full_integration_test.sql "${container}:/tmp/phase2_full_integration_test.sql"
docker exec $container psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex_full_test -f /tmp/phase2_full_integration_test.sql
```

The verified result was **62 passed, 0 failed**. The expected final `ROLLBACK` removes the test fixture rows.

### Troubleshooting

| Problem | What to check |
| --- | --- |
| `docker` command not found | Install/start Docker Desktop and restart terminal |
| Port `5401` already in use | Choose an available host port, for example `-p 5402:5432`, and use that port in your editor |
| `container not found` | Use the actual name from `docker ps -a` |
| `database "vitanex" does not exist` | Connect to `postgres`, list databases, and create `vitanex` once |
| `relation already exists` | You are running initialization SQL on an existing schema; do not drop tables casually |
| SQL red squiggles about `IDENTITY` | Make sure the editor uses PostgreSQL, not the MSSQL extension |
| Notebook says kernel missing | Use the PowerShell + `docker exec ... psql` command instead |

## Database layout

The PostgreSQL database contains **22 tables** covering users, patients, clinicians,
devices, vital readings, monitoring plans and schedules, alerts, clinical reviews,
follow-ups, and notifications.

### Entity relationship diagram

The complete entity relationship diagram is maintained in
[`docs/vitanex_erd.mmd`](docs/vitanex_erd.mmd).

The diagram represents all 22 tables and their 45 foreign-key constraints,
including optional relationships and one-to-one relationships. It is a
reference for understanding the database structure; the SQL schema files
remain the authoritative definitions.

### Database files

| Path | Purpose |
| --- | --- |
| `database/setup_database.sql` | PostgreSQL setup entry point, run with `psql` |
| `database/schema/01_core_tables.sql` | Core user, patient, clinician, and device tables |
| `database/schema/02_vital_readings.sql` | Vital reading tables and measurement types |
| `database/schema/03_monitoring_schedule.sql` | Monitoring schedules and scheduled occurrences |
| `database/schema/04_clinical_tables.sql` | Alerts, evidence, reviews, notes, follow-ups, and notifications |
| `database/indexes/` | Database indexes |
| `database/constraints/` | Integrity functions, checks, and triggers |
| `database/security/` | Database roles, grants, and row-level security definitions |
| `tests/database/` | Database validation, integration, and workflow tests |

### Important relationship and integrity rules

- Patient and clinician accounts are optional one-to-one relationships with `user_account`.
- A vital reading may have a corresponding blood pressure detail, sleep session, or step aggregate record.
- The reading subtype tables use composite foreign keys `(reading_id, vital_type_id)` to ensure that each subtype matches the correct vital reading and measurement type.
- `vital_reading` uses the composite foreign key `(device_id, patient_id)` to ensure that a device belongs to the patient associated with the reading.
- Notification constraints enforce exactly one recipient and validate the relationship between notification types and their sources.
- Monitoring schedule and vital reading constraints enforce consistency between the expected source and device assignment.
- Four foreign-key relationships use `ON DELETE CASCADE` for reading-dependent detail and context records. The other foreign keys use `ON DELETE NO ACTION`.

The schema also uses primary keys, unique constraints, check constraints, defaults, and timestamp fields to enforce data integrity. The ER diagram focuses on entities and relationships; consult the SQL definitions for the complete constraints and defaults.

Setup creates tables in dependency order, then installs indexes, integrity functions and triggers, and role policies. The schema script for vital readings seeds the nine measurement types.

## Synthetic monitoring data

From the repository root, generate the eight monitoring CSVs:

```powershell
python -c "from data.generators.generate_dataset import generate_dataset; print(generate_dataset())"
```

The output is written to `data/generated/`. The generator currently assumes patient IDs 1–3,000 belong to clinician ID 1 and uses an empty device list. Reconcile those assumptions with the shared master data before loading these CSVs.

## Security and configuration

- `user_account` stores a **password hash**, not a plaintext password. FastAPI implements Argon2 password hashing and verification.
- The roles and row-level security policies must be tested with restricted database roles, not only the PostgreSQL superuser.
- Keep real credentials in environment variables or a local `.env` file that is excluded from Git. Use the tracked placeholder `.env.example` as a reference; do not overwrite a configured local `.env`.
- Do **not** commit database volumes, dumps containing secrets, Python virtual environments, Node dependencies, or generated datasets unless the team explicitly approves a small sample.

## Backend setup and integration

Install the dependencies from the repository root:

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-test.txt
```

For a new local configuration, copy `.env.example` to `.env` and replace all credential placeholders. Preserve existing local settings if already configured. The database owner must provision the API login with the approved auth, patient and clinician role memberships, and a separate worker login with `vitanex_service` membership. See [clinical runbook](docs/clinical_runbook.md) for worker provisioning. Do not grant service-role membership to the API login.

Start the local API with `python -m uvicorn backend.main:app --reload`; Swagger is available at `http://127.0.0.1:8000/docs`. A worker cycle can be run with `python -m backend.services.run_workers` after checking the target database. A production scheduler is not configured by these commands.

See [integration testing instructions and results](tests/INTEGRATION_README.md) for isolated test database setup and the December 3 verified results. The final integration run passed 16/16 groups; it is not exhaustive verification of every requirement. No automatic plan status transition is being introduced at this stage.

## Collaboration

Use feature branches and pull requests for changes to shared database scripts and data pipelines.

## Delivery targets

- **December 1, 2026:** Internal application-completion target.
- **December 9, 2026:** Final project submission and accessible application URL.
- **December 10, 2026:** Final presentation.

The final application must be hosted so classmates can use it in a browser without a team member's laptop running. The local Docker database is for development, not the public deployment.
