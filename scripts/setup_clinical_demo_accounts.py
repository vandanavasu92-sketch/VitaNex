import argparse
import subprocess
from getpass import getpass

from pwdlib import PasswordHash


def main():
    parser = argparse.ArgumentParser(
        description="Enable synthetic accounts for clinical workflow testing."
    )

    parser.add_argument(
        "--container",
        default="vitanex_postgres",
    )

    parser.add_argument(
        "--database",
        default="vitanex_phase2_demo",
    )

    parser.add_argument(
        "--db-user",
        default="postgres",
    )

    args = parser.parse_args()

    password = getpass("Enter a temporary demo password: ")
    confirmation = getpass("Confirm demo password: ")

    if not password or password != confirmation:
        raise SystemExit("Passwords are empty or do not match.")

    password_hash = PasswordHash.recommended().hash(password)

    sql = """
    BEGIN;

    UPDATE public.user_account
    SET password_hash = :'password_hash'
    WHERE user_id IN (
        SELECT DISTINCT ON (role) user_id
        FROM public.user_account
        WHERE role IN ('CLINICIAN', 'PATIENT')
          AND account_status = 'ACTIVE'
          AND email LIKE '%@vitanex.example'
          AND (
              password_hash IS NULL
              OR password_hash NOT LIKE '$argon2%'
          )
        ORDER BY role, user_id
    )
    RETURNING email, role, account_status;

    COMMIT;
    """

    subprocess.run(
        [
            "docker", "exec", "-i", args.container,
            "psql",
            "-U", args.db_user,
            "-d", args.database,
            "-v", "ON_ERROR_STOP=1",
            "-v", f"password_hash={password_hash}",
        ],
        input=sql,
        text=True,
        check=True,
    )

    print("Demo account setup finished.")


if __name__ == "__main__":
    main()