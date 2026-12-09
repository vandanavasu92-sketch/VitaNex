"""Storage measurements and the simulation's write budget."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal


MB = 1_000_000


@dataclass(frozen=True)
class StorageSample:
    bytes_used: int
    measured_at: datetime
    source: str


def operator_project_storage(env):
    amount = env.get("SIMULATION_PROJECT_STORAGE_MB", "")
    measured = env.get("SIMULATION_PROJECT_STORAGE_MEASURED_AT", "")
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", amount) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})", measured,
    ):
        return None
    try:
        timestamp = datetime.fromisoformat(measured)
    except ValueError:
        return None
    return StorageSample(int(Decimal(amount) * MB), timestamp, "operator_verified_project_storage")


def project_storage_decision(sample, now, growth_bytes, warning_mb, stop_mb):
    if sample is not None and sample.measured_at > now:
        sample = None
    return storage_decision(sample, now, growth_bytes, warning_mb, stop_mb)


def local_postgres_storage(cur):
    cur.execute("""
        SELECT pg_database_size(current_database()) AS bytes_used,
               clock_timestamp() AS measured_at
    """)
    row = cur.fetchone()
    return StorageSample(row["bytes_used"], row["measured_at"], "postgres_database_size")


def storage_decision(sample, now, growth_bytes, warning_mb, stop_mb):
    """Return JSON-ready metrics and a suspension reason, if any."""
    metrics = {"projected_growth_mb": growth_bytes / MB}
    if (
        not isinstance(sample, StorageSample)
        or type(sample.bytes_used) is not int
        or sample.bytes_used <= 0
        or not isinstance(sample.measured_at, datetime)
        or sample.measured_at.utcoffset() is None
        or not timedelta(seconds=-5) <= now - sample.measured_at <= timedelta(minutes=2)
    ):
        return metrics, "storage_metric_unavailable_or_invalid"

    projected = sample.bytes_used + growth_bytes
    metrics.update(
        storage_source=sample.source,
        storage_measured_at=sample.measured_at.isoformat(),
        storage_used_mb=sample.bytes_used / MB,
        projected_storage_mb=projected / MB,
        storage_warning=projected >= warning_mb * MB,
    )
    if sample.bytes_used >= stop_mb * MB:
        return metrics, "storage_stop_threshold"
    if projected >= stop_mb * MB:
        return metrics, "projected_storage_stop_threshold"
    return metrics, None


def estimate_growth(readings, occurrences, rules, *, device_syncs=0):
    """Budget for heap and index pages, clinical rows and allocation headroom."""
    return 256_000 + readings * 2048 + occurrences * 1024 + rules * 16_384 + device_syncs * 2048
