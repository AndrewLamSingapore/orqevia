"""Exercise atomic PostgreSQL quota admission across independent connections."""

import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg

WINDOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
ADMIT = """
INSERT INTO csd_quota_counter (tenant_id, window_start, admitted)
VALUES (%s, %s, 1)
ON CONFLICT (tenant_id, window_start)
DO UPDATE SET admitted = csd_quota_counter.admitted + 1
WHERE csd_quota_counter.admitted < 16
RETURNING admitted
"""


def connect():
    # Intentionally restricted to the disposable CI service identity and port.
    if os.environ.get("ORQEVIA_QUOTA_LAB") != "1":
        raise RuntimeError("Explicit disposable quota lab opt-in required")
    return psycopg.connect(
        host="127.0.0.1",
        port=55432,
        dbname="orqevia_csd_quota",
        user="orqevia_csd_quota",
        password=os.environ["ORQEVIA_QUOTA_LAB_PASSWORD"],
        connect_timeout=5,
        options="-c statement_timeout=5000",
        autocommit=True,
    )


def run():
    with connect() as conn:
        conn.execute(Path(__file__).with_name("quota_schema.sql").read_text(encoding="utf-8"))
    first, second = uuid.uuid4(), uuid.uuid4()

    def admit(tenant, window):
        with connect() as conn:
            row = conn.execute(ADMIT, (tenant, window)).fetchone()
            return row[0] if row is not None else None

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda _: admit(first, WINDOW), range(100)))

    admitted = sorted(value for value in results if value is not None)
    refused = results.count(None)
    if admitted != list(range(1, 17)) or refused != 84:
        raise RuntimeError("Atomic quota contention test failed")
    if admit(second, WINDOW) != 1 or admit(first, WINDOW + timedelta(minutes=1)) != 1:
        raise RuntimeError("Independent identity/window test failed")
    with connect() as conn:
        count = conn.execute(
            "SELECT admitted FROM csd_quota_counter WHERE tenant_id = %s AND window_start = %s",
            (first, WINDOW),
        ).fetchone()
    if count != (16,) or admit(first, WINDOW) is not None:
        raise RuntimeError("Durable quota cap failed")

    print(
        json.dumps(
            {
                "status": "PASS",
                "scope": "DISPOSABLE_POSTGRES_ATOMIC_QUOTA_PROOF",
                "attempts": 100,
                "worker_threads": 16,
                "admitted": len(admitted),
                "refused": refused,
                "durable_count": count[0],
                "independent_identity": "PASS",
                "independent_window": "PASS",
                "production_ingress_enabled": False,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    run()
