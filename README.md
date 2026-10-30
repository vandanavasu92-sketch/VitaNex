# VitaNex

**Team Cognix 3.0 | DBMS Course Project**

VitaNex is a remote patient-monitoring application designed to help patients record measurements and clinicians review readings, alerts, and follow-up tasks. The application uses PostgreSQL for its relational data model, with a planned FastAPI backend and React frontend.

## Project status

The repository is being assembled by the three team members. **The SQL currently checked in for Phase 2 is Member 1's contribution only**, not the complete database installation. Please do not attempt to initialize a fresh database using only these files.

- **Phase 1:** Local development environment and GitHub repository setup.
- **Phase 2 — Member 1:** Core user, device, and monitoring tables; associated integrity index, triggers, and access controls.
- **Phase 2 — Members 2 and 3:** Reading-related and clinical-workflow SQL will be integrated separately.
- **Later phases:** Synthetic data loading, access-control validation, backend APIs, frontend, testing, and public deployment.

## Development tools

- Git and VS Code
- Docker Desktop with PostgreSQL (or an equivalent local PostgreSQL installation)
- PostgreSQL 14.8 or a compatible version
- DBeaver or a PostgreSQL query editor (optional)
- Python and Node.js will be needed when the backend and frontend are implemented

Each member runs a **separate local PostgreSQL database**. GitHub stores the project code, not the running database or its Docker volume.

## Phase 1 — Local environment setup (all team members)

**Goal:** Each person can clone the code, start their own PostgreSQL instance, connect from VS Code, and run the **integrated** SQL setup when all three members' Phase 2 code has been merged. You do **not** need to write SQL inside Docker; Docker runs PostgreSQL, while VS Code stores and edits the project files.

### Step 1. Install and check development tools

Install **Git**, **VS Code**, and **Docker Desktop** (Docker Desktop must be running). You may use **DBeaver** to inspect the database, but it is optional. Python and Node.js will be installed when we begin the backend/frontend phases.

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

### Step 7. Run SQL files from the project (after Phase 2 integration)

From the **VitaNex project root** in PowerShell, the pattern used on the initial development machine was:

```powershell
Get-Content -Raw "database/schema/01_create_tables.sql" | docker exec -i vitanex_postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d vitanex
```

Replace the container name with your own; the original developer used `rutgers_postgresql`. `-v ON_ERROR_STOP=1` stops execution when PostgreSQL encounters an error.

**Do not run the Member 1-only `01_create_tables.sql` on an empty database yet.** It references Member 2's `vital_type` table through `monitoring_schedule`. When all members' SQL is merged and the creation order has been fixed, run **tables → required integrity indexes → triggers → roles/RLS → reference seed → verification**, using the agreed integrated script paths. The SQL files are not designed to be re-run on an already initialized database without a migration/reset plan.

### Step 8. Confirm reproducibility and protect local configuration

After integration, a teammate should be able to clone the repository, create an empty `vitanex` database, execute the documented scripts, and run the shared verification tests. The original development database reported **22 tables, 45 foreign keys, 86 CHECK constraints, 43 indexes, 25 custom triggers, and 24 RLS policies**; those are **baseline counts from the complete local version**, not expected counts from Member 1's partial files.

Do not commit `.env`, passwords, database volumes, local PostgreSQL dumps, or generated patient data. If a `.env.example` is later added, it should contain **placeholders only**. The large synthetic data loader is a **later phase**, not part of Phase 1.

### Troubleshooting

| Problem | What to check |
| --- | --- |
| `docker` command not found | Install/start Docker Desktop and restart terminal |
| Port `5401` already in use | Choose an available host port, for example `-p 5402:5432`, and use that port in your editor |
| `container not found` | Use the actual name from `docker ps -a` |
| `database "vitanex" does not exist` | Connect to `postgres`, list databases, and create `vitanex` once |
| `relation already exists` | You are running initialization SQL on an existing schema; do not drop tables casually |
| `relation "vital_type" does not exist` | The Member 1-only script is not a standalone setup; wait for Member 2 integration |
| SQL red squiggles about `IDENTITY` | Make sure the editor uses PostgreSQL, not the MSSQL extension |
| Notebook says kernel missing | Use the PowerShell + `docker exec ... psql` command instead |

## Phase 2 — Member 1 SQL contribution

| File | Included work |
| --- | --- |
| `database/schema/01_create_tables.sql` | `clinician`, `patient`, `user_account`, `device`, `device_status_history`, `monitoring_plan`, `monitoring_schedule` |
| `database/indexes/02_integrity_indexes.sql` | Unique partial index enforcing at most one active monitoring plan per patient |
| `database/constraints/03_integrity_triggers.sql` | Member 1's patient DOB, clinician/plan, device, and account-email integrity triggers and their functions |
| `database/security/04_roles_rls.sql` | Member 1's authentication role grants, helper functions, and row-level security policies |

### Integration dependencies and execution order

The `monitoring_schedule` table has a foreign key to `vital_type`, which belongs to Member 2. **Do not remove that foreign key.** The team must integrate the SQL in an order that creates the referenced tables before dependent tables (for example, create Member 1's core tables, then `vital_type`, then `monitoring_schedule`).

After the full set of 22 tables is integrated, the combined database setup should follow this logical order:

1. Create all tables in foreign-key dependency order.
2. Create required uniqueness/integrity indexes.
3. Create integrity functions and triggers.
4. Create roles, grants, and RLS policies.
5. Insert shared `vital_type` reference records **once**, using Member 2's seed script.
6. Run structural and functional tests before loading the large synthetic dataset.

The filenames are retained from the shared project, but **the Member 1-only contents are not a standalone runnable full-schema setup**. Running them against an existing populated database may cause duplicate-object errors. Use a separate empty test database for the integrated installation test; do not drop tables or data from an existing working database.

## Security and configuration

- `user_account` stores a **password hash**, not a plaintext password. Password hashing and verification are planned in the FastAPI authentication code.
- The roles and row-level security policies must be tested with restricted database roles, not only the PostgreSQL superuser.
- Keep real credentials in environment variables or a local `.env` file that is excluded from Git. Commit only a placeholder `.env.example` if the team creates one.
- Do **not** commit database volumes, dumps containing secrets, Python virtual environments, Node dependencies, or generated datasets unless the team explicitly approves a small sample.

## Collaboration

Each member contributes their assigned Phase 2 SQL on a separate branch and opens a pull request for review. The shared `main` branch should contain an integrated, tested schema once all contributions are merged.

For the current Member 1 branch, review the staged changes before committing:

```bash
git status
git diff --cached --stat
```

## Delivery targets

- **December 1, 2026:** Internal application-completion target.
- **December 9, 2026:** Final project submission and accessible application URL.
- **December 10, 2026:** Final presentation.

The final application must be hosted so classmates can use it in a browser without a team member's laptop running. The local Docker database is for development, not the public deployment.
