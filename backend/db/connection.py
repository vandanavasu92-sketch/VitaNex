import os

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()


def get_api_connection():
    """Restricted connection for JWT identity checks and RLS queries."""
    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_API_USER"],
        password=os.environ["DB_API_PASSWORD"],
        row_factory=dict_row,
    )
