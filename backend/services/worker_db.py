import os
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row

@contextmanager
def worker_connection():
    """Connect with a dedicated worker login that is a member of vitanex_service.

    DB_WORKER_USER must have SELECT access to the source tables used by
    the workers, along with the required permissions for clinical workflows.
    This module does not modify database permissions.
    """
    required = ('DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_WORKER_USER', 'DB_WORKER_PASSWORD')
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError('Missing worker database settings: ' + ', '.join(missing))
    with psycopg.connect(
        host=os.environ['DB_HOST'], port=os.environ['DB_PORT'], dbname=os.environ['DB_NAME'],
        user=os.environ['DB_WORKER_USER'], password=os.environ['DB_WORKER_PASSWORD'],
        row_factory=dict_row,
    ) as conn:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute('SET LOCAL ROLE vitanex_service')
            yield conn, cur
