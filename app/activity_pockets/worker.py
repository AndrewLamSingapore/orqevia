"""Independent, sequential Factory worker; no inference queue or sandbox service."""

from contextlib import asynccontextmanager
import argparse
import json
import signal
import sys
import threading


class Worker:
    def __init__(self, factory, *, interval_seconds=2):
        if not 0.01 <= interval_seconds <= 60:
            raise ValueError("worker observation interval must be between 0.01 and 60 seconds")
        self.factory, self.interval = factory, interval_seconds
        self.stop_event = threading.Event()
        self.thread = None
        self._productive_ticks = 0

    def once(self):
        try:
            self.factory.archive_expired_outputs()
            result = self.factory.tick()
            state = result["status"]
        except Exception as exc:
            # Surface a fixed failure type; leave the lease to fenced recovery.
            result, state = (
                {"status": "DEPENDENCY_UNAVAILABLE", "error_type": type(exc).__name__},
                "DEPENDENCY_UNAVAILABLE",
            )
        with self.factory.store.transaction() as db:
            db.execute(
                "INSERT INTO pocket_worker VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET "
                "observed=excluded.observed,state=excluded.state",
                (self.factory.clock(), state),
            )
        return result

    def _wait_after(self, result):
        # Drain a bounded ready backlog without paying the idle observation
        # interval after every successful transition. No extra workers or
        # bypass of source leases, due times, recovery or stop checks.
        productive = isinstance(result, dict) and (
            (result.get("status") in {"READY", "COMPLETED"} and bool(result.get("output_id")))
            or (result.get("status") == "EVALUATED" and bool(result.get("evaluation")))
        )
        if productive:
            self._productive_ticks += 1
            if self._productive_ticks < 8:
                return
        self._productive_ticks = 0
        self.stop_event.wait(self.interval)

    def _run(self):
        while not self.stop_event.is_set():
            result = None
            try:
                result = self.once()
            except Exception as exc:
                # Storage itself can be temporarily unavailable; retry the next observation.
                print(
                    json.dumps(
                        {
                            "component": "activity-pocket-worker",
                            "status": "STORAGE_UNAVAILABLE",
                            "error_type": type(exc).__name__,
                        }
                    ),
                    file=sys.stderr,
                    flush=True,
                )
            self._wait_after(result)

    def start(self):
        if self.thread is None or not self.thread.is_alive():
            self.stop_event.clear()
            self._productive_ticks = 0
            self.thread = threading.Thread(target=self._run, name="activity-pocket-worker", daemon=True)
            self.thread.start()
        return self

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=25)


@asynccontextmanager
async def lifespan(application):
    from .api import default_factory

    worker = Worker(default_factory()).start()
    try:
        yield
    finally:
        worker.stop()


def main():
    from .api import default_factory

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="execute one durable transition and print its receipt")
    args = parser.parse_args()
    worker = Worker(default_factory())
    if args.once:
        print(json.dumps(worker.once(), sort_keys=True))
        return
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: worker.stop_event.set())
    try:
        while not worker.stop_event.is_set():
            result = worker.once()
            print(json.dumps(result, sort_keys=True), flush=True)
            worker._wait_after(result)
    finally:
        worker.stop()


if __name__ == "__main__":
    main()
