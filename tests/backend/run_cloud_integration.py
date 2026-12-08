"""Run integration tests against the dedicated Neon test database."""

import argparse
import os
from contextlib import contextmanager
from getpass import getpass

from integration_support import Suite, require


EXPECTED_HOST = os.getenv("VITANEX_CLOUD_TEST_HOST", "")
EXPECTED_DATABASE = os.getenv("VITANEX_CLOUD_TEST_DB", "")

EMPTY_TABLES = (
    "clinician",
    "patient",
    "user_account",
    "device",
    "monitoring_plan",
    "vital_reading",
    "notification",
    "alert",
    "follow_up",
)


@contextmanager
def cloud_session():
    import psycopg
    from psycopg.rows import dict_row
    from psycopg import sql

    # Require an explicitly authorized, isolated Neon test target.
    require(
        bool(EXPECTED_HOST)
        and EXPECTED_HOST.endswith(".neon.tech")
        and "-pooler." not in EXPECTED_HOST,
        "Configure VITANEX_CLOUD_TEST_HOST with a direct Neon endpoint.",
    )

    require(
        EXPECTED_DATABASE.startswith("vitanex_integration_test_cloud_")
        and len(EXPECTED_DATABASE) > len("vitanex_integration_test_cloud_"),
        "Configure a dedicated VITANEX_CLOUD_TEST_DB test database.",
    )

    # Restrict execution to the designated cloud test database.
    require(
        os.getenv("DB_HOST") == EXPECTED_HOST,
        "Refusing connection: unexpected cloud endpoint.",
    )
    require(
        os.getenv("DB_NAME") == EXPECTED_DATABASE,
        "Refusing connection: unexpected database name.",
    )
    require(
        os.getenv("DB_PORT") == "5432",
        "Unexpected database port.",
    )

    expected_roles = {
        "DB_ADMIN_USER": "vitanex_owner",
        "DB_API_USER": "vitanex_api",
        "DB_WORKER_USER": "vitanex_worker",
    }

    for variable, expected in expected_roles.items():
        require(
            os.getenv(variable) == expected,
            f"Unexpected role configuration: {variable}",
        )

    for variable in (
        "DB_API_PASSWORD",
        "DB_WORKER_PASSWORD",
        "JWT_SECRET_KEY",
    ):
        require(
            bool(os.getenv(variable)),
            f"Missing environment variable: {variable}",
        )

    # Validate authentication and cloud security configuration.
    expected_settings = {
        "JWT_ALGORITHM": "HS256",
        "JWT_EXPIRE_MINUTES": "60",
        "VITANEX_LOCAL_RESET_DEMO": "false",
        "VITANEX_LOCAL_EMAIL_CHANGE_DEMO": "false",
    }

    for variable, expected in expected_settings.items():
        require(
            os.getenv(variable) == expected,
            f"Unexpected or missing configuration: {variable}",
        )

    require(
        os.getenv("PGSSLMODE") == "verify-full",
        "Full SSL certificate and hostname verification is required.",
    )
    require(
        os.path.isfile(os.getenv("PGSSLROOTCERT", "")),
        "A valid SSL root certificate file is required.",
    )
    require(
        os.getenv("PGCHANNELBINDING") == "require",
        "Channel binding must be required.",
    )

    print("\nCloud integration test configuration")
    print("Host:", EXPECTED_HOST)
    print("Database:", EXPECTED_DATABASE)
    print("WARNING: Integration tests commit test records.")
    print("Run only against an isolated, empty test database.")
    print("No automatic cleanup will be performed.")

    confirmation = input(
        "\nEnter the exact test database name to continue: "
    ).strip()

    require(
        confirmation == EXPECTED_DATABASE,
        "Database confirmation failed.",
    )

    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.db.connection import get_api_connection
    from backend.services.worker_db import worker_connection

    admin_password = getpass("Neon database admin password: ")

    with psycopg.connect(
        host=EXPECTED_HOST,
        port=5432,
        dbname=EXPECTED_DATABASE,
        user="vitanex_owner",
        password=admin_password,
        row_factory=dict_row,
        autocommit=True,
        connect_timeout=15,
    ) as db:

        require(
            db.pgconn.ssl_in_use,
            "Admin connection is not encrypted.",
        )

        identity = db.execute("""
            SELECT
                current_database() AS database_name,
                session_user AS login_role,
                current_user AS active_role
        """).fetchone()

        require(
            identity["database_name"] == EXPECTED_DATABASE
            and identity["login_role"] == "vitanex_owner"
            and identity["active_role"] == "vitanex_owner",
            "Unexpected administrative connection identity.",
        )

        # Prevent execution against previously populated databases.
        for table in EMPTY_TABLES:
            query = sql.SQL(
                "SELECT COUNT(*) AS n FROM {}.{}"
            ).format(
                sql.Identifier("public"),
                sql.Identifier(table),
            )

            count = db.execute(query).fetchone()["n"]

            require(
                count == 0,
                f"Refusing non-empty test table: {table}",
            )

        print("PASS: Dedicated test database is empty.")

        # Validate the existing API connection.
        with get_api_connection() as api_conn:

            require(
                api_conn.pgconn.ssl_in_use,
                "API connection is not encrypted.",
            )

            identity = api_conn.execute("""
                SELECT
                    current_database() AS database_name,
                    session_user AS login_role,
                    current_user AS active_role
            """).fetchone()

            require(
                identity["database_name"] == EXPECTED_DATABASE
                and identity["login_role"] == "vitanex_api"
                and identity["active_role"] == "vitanex_api",
                "Unexpected API connection identity.",
            )

            for role in (
                "vitanex_api",
                "vitanex_auth",
                "vitanex_patient",
                "vitanex_clinician",
            ):
                with api_conn.transaction(force_rollback=True):
                    api_conn.execute(
                        sql.SQL("SET LOCAL ROLE {}").format(
                            sql.Identifier(role)
                        )
                    )

                    attributes = api_conn.execute("""
                        SELECT
                            rolsuper,
                            rolbypassrls
                        FROM pg_roles
                        WHERE rolname = current_user
                    """).fetchone()

                    require(
                        not attributes["rolsuper"]
                        and not attributes["rolbypassrls"],
                        f"Unsafe API role: {role}",
                    )

        print("PASS: API connection and restricted roles.")

        # Validate the existing worker connection.
        with worker_connection() as (worker_conn, cur):

            require(
                worker_conn.pgconn.ssl_in_use,
                "Worker connection is not encrypted.",
            )

            cur.execute("""
                SELECT
                    current_database() AS database_name,
                    session_user AS login_role,
                    current_user AS active_role,
                    row_security_active(
                        'public.vital_reading'
                     ) AS rls_active,
                    (
                        SELECT rolbypassrls
                        FROM pg_roles
                        WHERE rolname = current_user
                    ) AS bypass_rls,
                    (
                        SELECT relrowsecurity
                        FROM pg_class
                        WHERE oid = 'public.vital_reading'::regclass
                    ) AS table_rls_enabled
            """)

            identity = cur.fetchone()

            require(
                identity["database_name"] == EXPECTED_DATABASE
                and identity["login_role"] == "vitanex_worker"
                and identity["active_role"] == "vitanex_service"
                and not identity["rls_active"]
                and identity["bypass_rls"]
                and identity["table_rls_enabled"],
                "Unexpected worker identity or RLS bypass configuration.",
            )

        print("PASS: Worker connection and authorized RLS bypass.")
        print("All cloud safety checks passed.\n")

        with TestClient(
            app,
            client=("127.0.0.1", 50000),
        ) as client:
            yield Suite(db, client)

def cloud_password_reset_test(s):
    """Verify that local demo password reset is blocked in cloud testing."""
    from fastapi.testclient import TestClient
    from backend.main import app

    body = dict(
        account_type="PATIENT",
        account_id=s.p1,
        email=s.email,
        first_name="Integration",
        last_name="Patient1",
        date_of_birth="1990-01-01",
        new_password=s.password + "-new",
        confirm_password=s.password + "-new",
    )

    require(
        os.getenv("VITANEX_LOCAL_RESET_DEMO") == "false",
        "Demo password reset must be disabled.",
    )

    # Verify rejection when the demo feature is disabled.
    denied = s.call(
        "POST",
        "/auth/forgot-password/reset",
        expected=403,
        json=body,
    )

    require(
        denied.get("detail") == "Demo password reset is disabled",
        "Unexpected password reset rejection reason.",
    )

    # Simulate a non-local HTTP client in the isolated test process.
    try:
        os.environ["VITANEX_LOCAL_RESET_DEMO"] = "true"

        with TestClient(
            app,
            client=("203.0.113.10", 50000),
        ) as remote_client:
            response = remote_client.post(
                "/auth/forgot-password/reset",
                json=body,
            )

            require(
                response.status_code == 403,
                "Non-local password reset was not rejected.",
            )

            require(
                response.json().get("detail")
                == "Demo password reset is disabled",
                "Unexpected non-local rejection reason.",
            )

    finally:
        os.environ["VITANEX_LOCAL_RESET_DEMO"] = "false"

    # Verify that the attempted password change did not succeed.
    s.call(
        "POST",
        "/auth/login",
        expected=401,
        json={
            "email": s.email,
            "password": body["new_password"],
        },
    )

    # Verify that the original password remains valid.
    s.pt1 = s.login(
        s.email,
        "PATIENT",
        s.p1,
        s.password,
    )

def main():
    from phase4_full_integration_test import run as phase4
    from phase5_full_integration_test import run as phase5
    from test_notification_security import run as security

    parser = argparse.ArgumentParser(
        description="Run isolated cloud integration tests."
    )

    parser.add_argument(
        "--phase",
        choices=("4", "5", "all"),
        default="all",
    )

    args = parser.parse_args()

    with cloud_session() as suite:
        phase4(suite)

        if args.phase != "4":
            phase5(
                suite,
                password_reset_test=cloud_password_reset_test,
            )

        if args.phase == "all":
            security(suite)

    print("\nCloud integration tests completed successfully.")


if __name__ == "__main__":
    main()