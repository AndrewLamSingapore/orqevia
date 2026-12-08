"""Reuse HTTP admission tests through the restricted database function only."""

import asyncio

from labs.csd.infrastructure.quota.http_qualify import run
from labs.csd.infrastructure.quota.restricted_qualify import runtime_connect


def restricted_admit(conn, identity):
    row = conn.execute("SELECT * FROM csd_quota_private.admit(%s)", (identity,)).fetchone()
    if row is None or type(row[0]) is not bool or type(row[1]) is not int:
        raise RuntimeError("Invalid quota function result")
    if (row[0] and row[1] != 0) or (not row[0] and not 1 <= row[1] <= 3600):
        raise RuntimeError("Invalid quota function decision")
    return row


if __name__ == "__main__":
    asyncio.run(run(runtime_connect, restricted_admit, "csd_quota_private.counter"))
