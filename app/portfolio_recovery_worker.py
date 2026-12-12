"""Bounded local portfolio recovery loop; caller owns service lifecycle.

No transport, credentials, authority grants, background thread creation, or
deployment activation. Only EventFabric's already-marked events are eligible.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

LOGGER = logging.getLogger(__name__)


class PortfolioRecoveryWorker:
    def __init__(self, fabric: Any, *, interval_seconds: int = 15, batch_size: int = 20):
        if type(interval_seconds) is not int or not 5 <= interval_seconds <= 300:
            raise ValueError("interval_seconds must be an integer from 5 to 300")
        if type(batch_size) is not int or not 1 <= batch_size <= 100:
            raise ValueError("batch_size must be an integer from 1 to 100")
        self._fabric = fabric
        self._interval = interval_seconds
        self._batch_size = batch_size
        self._cursor = ""
        self._owner = threading.Lock()

    def run(self, stop: threading.Event) -> None:
        """Run on the caller-owned worker thread until its stop event is set.

        One page per cycle, then wait. Continue past permanently failed rows
        and restart the sweep at the beginning after the final page. A failed
        database cycle retains its cursor, rather than losing pending work.
        Single ownership is enforced per instance, not across processes.
        """
        if not self._owner.acquire(blocking=False):
            raise RuntimeError("portfolio recovery worker already running")
        try:
            while not stop.is_set():
                started = time.monotonic_ns()
                try:
                    result = self._fabric.recover_pending(limit=self._batch_size, after_event_id=self._cursor)
                    attempted = result["attempted"]
                    projected = result["projected"]
                    cursor = result["next_after_event_id"]
                    if (
                        type(attempted) is not int
                        or type(projected) is not int
                        or not 0 <= projected <= attempted <= self._batch_size
                        or (
                            cursor is not None
                            and (not isinstance(cursor, str) or cursor <= self._cursor or attempted != self._batch_size)
                        )
                        or (cursor is None and attempted == self._batch_size)
                    ):
                        raise ValueError("invalid local recovery receipt")
                    self._cursor = cursor or ""
                    level = logging.WARNING if projected < attempted else logging.INFO
                    LOGGER.log(
                        level,
                        "portfolio_recovery_cycle attempted=%s projected=%s failed_in_page=%s "
                        "page_saturated=%s cycle_ms=%s",
                        attempted,
                        projected,
                        attempted - projected,
                        cursor is not None,
                        (time.monotonic_ns() - started) // 1_000_000,
                    )
                except Exception as exc:
                    # No event IDs, data, or exception text in operational logs.
                    LOGGER.warning(
                        "portfolio_recovery_cycle_failed error=%s cycle_ms=%s",
                        type(exc).__name__,
                        (time.monotonic_ns() - started) // 1_000_000,
                    )
                stop.wait(self._interval)
        finally:
            self._owner.release()
