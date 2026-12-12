"""Opt-in production ownership for the bounded local recovery worker.

A dedicated SQLite write transaction fences concurrent processes sharing the
same local data volume. It is not a distributed lease across separate volumes.
No network transport or additional evidence authority is introduced.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Callable

from .portfolio_recovery_worker import PortfolioRecoveryWorker

LOGGER = logging.getLogger(__name__)


class RecoveryService:
    def __init__(self, root: Path, fabric_factory: Callable, *, retry_seconds: int = 15):
        self._root = root
        self._factory = fabric_factory
        self._retry = retry_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="orqevia-portfolio-recovery", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 20) -> bool:
        self._stop.set()
        self._thread.join(timeout=timeout)
        if self._thread.is_alive():
            LOGGER.error("portfolio_recovery_shutdown_timeout")
            return False
        return True

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._root.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(
                    self._root / "portfolio-recovery-owner.db", timeout=0
                )) as lock:
                    # Keep the connection and its write lock until the worker
                    # really exits, including a slow shutdown. Process exit
                    # releases the operating-system SQLite lock.
                    lock.execute("BEGIN IMMEDIATE")
                    if self._stop.is_set():
                        return
                    LOGGER.info("portfolio_recovery_owner_acquired")
                    PortfolioRecoveryWorker(self._factory()).run(self._stop)
            except Exception as exc:
                LOGGER.warning("portfolio_recovery_owner_unavailable error=%s", type(exc).__name__)
            self._stop.wait(self._retry)


def start_configured_recovery() -> RecoveryService | None:
    flag = os.getenv("ORQEVIA_PORTFOLIO_RECOVERY_ENABLED", "0")
    if flag == "0":
        return None
    if flag != "1":
        LOGGER.error("portfolio_recovery_invalid_enablement")
        return None

    from .event_fabric import EventFabric
    from .memory import MemoryStore

    root = Path(os.getenv("ORQEVIA_DATA_DIR", "/data").strip() or "/data").resolve()
    service = RecoveryService(
        root, lambda: EventFabric(str(root / "portfolio-events.db"), memory=MemoryStore())
    )
    service.start()
    return service
