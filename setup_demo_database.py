"""Create and load a fresh VitaNex demo database in an existing Docker container.

Place this file in the VitaNex repository root. See --help for options.
"""

import argparse
from datetime import date
from pathlib import Path
import subprocess
import sys
import os
from dotenv import load_dotenv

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
        default="vitanex_demo",
        help="Fresh demo database name (default: vitanex_demo)",
    )
    parser.add_argument(
        "--db-user",
        default=os.getenv("DB_ADMIN_USER", "postgres"),
        help="PostgreSQL setup user",
    )
    parser.add_argument("--start-date", type=date.fromisoformat, help="Requires a generator with custom date support")
    parser.add_argument("--end-date", type=date.fromisoformat, help="Requires a generator with custom date support")
    args = parser.parse_args()

    if (args.start_date is None) != (args.end_date is None):
        parser.error("pass --start-date and --end-date together")
    if args.start_date is not None:
        parser.error("Custom observation dates are not currently supported.")

    generators = [
        [sys.executable, "-m", "data.generators.core_data"],
        [
            sys.executable,
            "-c",
            "from data.generators.generate_dataset import generate_dataset; print(generate_dataset())",
        ],
    ]

    root = Path(__file__).resolve().parent
    loader = root / "data/loaders/load_demo_data.sql"
    for source in (root / "database/setup_database.sql", loader):
        if not source.is_file():
            parser.error(f"missing {source.relative_to(root)}. Use a checkout containing the database schema and demo data loader.")

    container = args.container
    psql = ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", args.db_user, "-d", args.database]
    try:
        subprocess.run(["docker", "exec", container, "pg_isready", "-U", args.db_user], check=True)
        print("Generating synthetic demo data...", flush=True)
        for generator in generators:
            subprocess.run(generator, cwd=root, check=True)

        staging = subprocess.check_output(
            ["docker", "exec", container, "mktemp", "-d", "/tmp/vitanex-demo.XXXXXXXX"],
            text=True,
        ).strip()
        try:
            subprocess.run(
                ["docker", "exec", container, "mkdir", "-p", f"{staging}/database",
                 f"{staging}/data/generated"],
                check=True,
            )
            for source, destination in (
                (str(root / "database") + "/.", f"{staging}/database/"),
                (str(root / "data/generated") + "/.", f"{staging}/data/generated/"),
                (str(loader), f"{staging}/load_demo_data.sql"),
            ):
                subprocess.run(["docker", "cp", source, f"{container}:{destination}"], check=True)

            print(f"Creating database {args.database} and applying the schema...", flush=True)
            subprocess.run(
                ["docker", "exec", container, "createdb", "-U", args.db_user, "--", args.database],
                check=True,
            )
            subprocess.run(
                ["docker", "exec", container, *psql, "-f", f"{staging}/database/setup_database.sql"],
                check=True,
            )
            print("Loading the demo CSVs...", flush=True)
            subprocess.run(
                ["docker", "exec", "-w", staging, container, *psql, "-v", "clinician_has_specialty=off", "-f", "load_demo_data.sql"],
                check=True,
            )
        finally:
            subprocess.run(["docker", "exec", container, "rm", "-r", "--", staging], check=False)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Demo database setup stopped: {exc}", file=sys.stderr)
        return 1

    print(f"Demo database setup complete. Database: {args.database}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

