"""Create and load a fresh VitaNex synthetic demo database in Docker.

Run this script from the VitaNex repository root. It creates a NEW database;
it never drops, truncates, or overwrites an existing database.
"""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

from dotenv import load_dotenv


def run(command, **kwargs):
    subprocess.run(command, check=True, **kwargs)


def main():
    root = Path(__file__).resolve().parent
    load_dotenv(root / ".env")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--container",
        default=os.getenv("DB_CONTAINER"),
        required=not bool(os.getenv("DB_CONTAINER")),
        help="Running PostgreSQL Docker container",
    )
    parser.add_argument(
        "--database",
        default="vitanex_phase2_demo",
        help="Name for a NEW database (default: vitanex_phase2_demo)",
    )
    parser.add_argument(
        "--db-user",
        default=os.getenv("DB_ADMIN_USER", "postgres"),
        help="PostgreSQL administrator login",
    )
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.database):
        parser.error("database name must contain only letters, digits, and underscores, and cannot start with a digit")

    database_dir = root / "database"
    loader = root / "data" / "loaders" / "load_demo_data.sql"
    clinical_data = root / "data" / "generators" / "clinical_demo_data.sql"
    validation = root / "tests" / "database" / "phase2_synthetic_data_validation.sql"

    required = [
        database_dir / "setup_database.sql",
        loader,
        clinical_data,
        validation,
        root / "data" / "generators" / "core_data.py",
        root / "data" / "generators" / "generate_dataset.py",
    ]
    missing = [path.relative_to(root) for path in required if not path.is_file()]
    if missing:
        parser.error("missing required project files: " + ", ".join(map(str, missing)))

    container = args.container
    try:
        run(["docker", "exec", container, "pg_isready", "-U", args.db_user, "-d", "postgres"])

        existing = subprocess.check_output(
            [
                "docker", "exec", container, "psql", "-X", "-A", "-t",
                "-U", args.db_user, "-d", "postgres", "-c",
                f"SELECT 1 FROM pg_database WHERE datname = '{args.database}'",
            ],
            text=True,
        ).strip()
        if existing == "1":
            raise RuntimeError(
                f"Database '{args.database}' already exists. Choose a new database name; no database was changed."
            )

        print("Generating the core synthetic records...", flush=True)
        run([sys.executable, "-m", "data.generators.core_data"], cwd=root)
        print("Generating monitoring plans, schedules, readings, and occurrences...", flush=True)
        run(
            [
                sys.executable,
                "-c",
                "from data.generators.generate_dataset import generate_dataset; print(generate_dataset())",
            ],
            cwd=root,
        )

        generated_dir = root / "data" / "generated"
        if not generated_dir.is_dir():
            raise RuntimeError("The generator did not create data/generated")

        staging = subprocess.check_output(
            ["docker", "exec", container, "mktemp", "-d", "/tmp/vitanex-phase2.XXXXXXXX"],
            text=True,
        ).strip()
        try:
            run(
                [
                    "docker", "exec", container, "mkdir", "-p",
                    f"{staging}/database", f"{staging}/data/generated",
                ]
            )
            run(["docker", "cp", str(database_dir) + "/.", f"{container}:{staging}/database/"])
            run(["docker", "cp", str(generated_dir) + "/.", f"{container}:{staging}/data/generated/"])
            run(["docker", "cp", str(loader), f"{container}:{staging}/load_demo_data.sql"])
            run(["docker", "cp", str(clinical_data), f"{container}:{staging}/clinical_demo_data.sql"])
            run(["docker", "cp", str(validation), f"{container}:{staging}/phase2_synthetic_data_validation.sql"])

            print(f"Creating new database '{args.database}'...", flush=True)
            run(["docker", "exec", container, "createdb", "-U", args.db_user, "--", args.database])

            psql = ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", args.db_user, "-d", args.database]
            print("Creating the VitaNex schema, constraints, indexes, and security policies...", flush=True)
            run(["docker", "exec", container, *psql, "-f", f"{staging}/database/setup_database.sql"])

            print("Loading core and monitoring synthetic data...", flush=True)
            run(
                [
                    "docker", "exec", "-w", staging, container,
                    *psql, "-v", "clinician_has_specialty=off", "-f", "load_demo_data.sql",
                ]
            )

            print("Loading clinical workflow synthetic data...", flush=True)
            run(["docker", "exec", "-w", staging, container, *psql, "-f", "clinical_demo_data.sql"])

            print("Validating expected row counts and relationships...", flush=True)
            run(
                [
                    "docker", "exec", "-w", staging, container,
                    *psql, "-f", "phase2_synthetic_data_validation.sql",
                ]
            )
        finally:
            subprocess.run(["docker", "exec", container, "rm", "-r", "--", staging], check=False)

    except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        print(f"Synthetic demo setup stopped: {exc}", file=sys.stderr)
        return 1

    print(f"Synthetic demo database created successfully: {args.database}")
    print("Generated CSV files remain in data/generated/ for repeatable local use.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
