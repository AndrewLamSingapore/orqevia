"""Bounded automatic recovery of the existing portfolio event inbox."""

import logging
import threading

LOGGER = logging.getLogger(__name__)


class RecoveryWorker:
    def __init__(self, factory, *, interval=15, limit=10):
        if not 0.01 <= interval <= 300 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("invalid recovery bounds")
        self.factory = factory
        self.interval = interval
        self.limit = limit
        self.cursor = ""
        self.stop_event = threading.Event()
        self.thread = None

    def once(self):
        result = self.factory().recover_pending(limit=self.limit, after_event_id=self.cursor)
        self.cursor = result["next_after_event_id"] or ""
        return result

    def _run(self):
        while not self.stop_event.is_set():
            try:
                result = self.once()
                if result["attempted"]:
                    LOGGER.info(
                        "portfolio_recovery attempted=%d projected=%d",
                        result["attempted"],
                        result["projected"],
                    )
            except Exception as exc:
                LOGGER.warning("portfolio_recovery_failed type=%s", type(exc).__name__)
            self.stop_event.wait(self.interval)

    def start(self):
        if self.thread is None or not self.thread.is_alive():
            self.stop_event.clear()
            self.thread = threading.Thread(target=self._run, name="orqevia-portfolio-recovery", daemon=True)
            self.thread.start()
        return self

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=30)
            if self.thread.is_alive():
                LOGGER.warning("portfolio_recovery_shutdown_pending")


def start_recovery():
    """Reuse the configured canonical store; never create a second event service."""
    from . import runtime

    return RecoveryWorker(lambda: runtime.events).start()
