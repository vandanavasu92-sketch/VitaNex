"""Process durable clinical evaluation jobs by reading ID."""

import asyncio
from contextlib import asynccontextmanager
import logging
import os
from time import monotonic

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.services.alert_engine import _evaluate_rule


logger = logging.getLogger(__name__)
LOGIN = "vitanex_reading_evaluator_login"
RETRY_INTERVAL_SECONDS = 15
RETRY_BATCH_SIZE = 10
MAX_RULES_PER_READING = 100


def enabled():
    return os.environ.get("READING_EVALUATION_ENABLED", "").lower() == "true"


def connect():
    host = os.environ["DB_HOST"]
    transport = {} if host in {"127.0.0.1", "::1"} else {
        "sslmode": "verify-full",
        "sslrootcert": os.environ.get("READING_EVALUATION_SSL_ROOT_CERT", "system"),
        "channel_binding": "require",
        "gssencmode": "disable",
        "sslcertmode": "disable",
    }
    conn = psycopg.connect(
        host=host, hostaddr="", port=os.environ["DB_PORT"], dbname=os.environ["DB_NAME"], user=LOGIN,
        password=os.environ["READING_EVALUATION_DB_PASSWORD"], row_factory=dict_row,
        connect_timeout=2, options="", **transport,
    )
    if transport and not conn.pgconn.ssl_in_use:
        conn.close()
        raise RuntimeError("Evaluator connection requires client-side TLS")
    return conn


def process_one(target_reading=None):
    """Evaluate an exact submitted reading, or claim one ready retry."""
    try:
        with connect() as conn, conn.cursor() as cur:
            deadline = monotonic() + 2.5
            cur.execute("SET LOCAL statement_timeout = '1500ms'")
            cur.execute("SET LOCAL lock_timeout = '500ms'")
            if conn.info.server_version >= 170000:
                cur.execute("SET LOCAL transaction_timeout = '2500ms'")
            cur.execute("SET LOCAL search_path = pg_catalog, public, pg_temp")
            cur.execute("SET LOCAL ROLE vitanex_reading_evaluator")
            cur.execute("SELECT * FROM reading_evaluation.claim(%s)", (target_reading,))
            reading = cur.fetchone()
            if reading is None:
                return "idle"

            try:
                # Roll back every clinical effect together while retaining the claim
                # long enough to schedule a retry on a recoverable SQL failure.
                with conn.transaction():
                    cur.execute("SELECT * FROM reading_evaluation.rules() LIMIT %s", (MAX_RULES_PER_READING + 1,))
                    rules = cur.fetchall()
                    if len(rules) > MAX_RULES_PER_READING:
                        raise RuntimeError("Reading exceeds the evaluation rule limit")
                    for rule in rules:
                        if monotonic() >= deadline:
                            raise TimeoutError("Reading evaluation exceeded its time budget")
                        matched = _evaluate_rule(cur, reading, rule)
                        if matched is not None:
                            kind, observed, baseline, details = matched
                            cur.execute(
                                "SELECT reading_evaluation.publish(%s, %s, %s, %s, %s)",
                                (rule["rule_id"], kind, observed, baseline, Jsonb(details)),
                            )
            except Exception as error:
                logger.warning("Reading evaluation will retry (%s)", type(error).__name__)
                cur.execute("SELECT reading_evaluation.complete(false)")
                return "pending"
            cur.execute("SELECT reading_evaluation.complete(true)")
            return "completed"
    except Exception as error:
        # The claim rolls back on disconnect or a transaction timeout. Avoid
        # logging exception text, which can contain database or reading data.
        logger.warning("Reading evaluation unavailable (%s)", type(error).__name__)
        return "unavailable"


def evaluate_submission(reading_id):
    status = process_one(reading_id)
    return "completed" if status == "completed" else "pending"


def process_pending():
    for _ in range(RETRY_BATCH_SIZE):
        if process_one() in {"idle", "unavailable"}:
            break


async def retry_loop(stop):
    while not stop.is_set():
        await asyncio.to_thread(process_pending)
        try:
            await asyncio.wait_for(stop.wait(), timeout=RETRY_INTERVAL_SECONDS)
        except TimeoutError:
            continue


@asynccontextmanager
async def lifespan(app):
    stop = asyncio.Event()
    retry_task = asyncio.create_task(retry_loop(stop)) if enabled() else None
    try:
        yield
    finally:
        stop.set()
        if retry_task is not None:
            await retry_task
