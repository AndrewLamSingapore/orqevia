"""Offline, revision-scoped cellular experiment on the existing operational DAG.

No app imports this module. The harness injects wrappers into the genuine
workflow engine only inside a disposable, single-caller qualification process.
All authorization, scheduling, independent verification, action records and
new artifact creation/readback remain in their original owning paths.
"""
from copy import deepcopy
from decimal import getcontext
import json
from threading import Lock
import time

from app import forecast_workflow, operational_workflows
from app.workflow_engine import execute

MAX_CELL_BYTES = 512_000
TABULAR = ("normalize", "total", "quality")
FORECAST = ("predict",)


def canonical(value):
    # Exact JSON bytes, NOT Python numeric equality (True == 1, 1 == 1.0).
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def decimal_policy():
    ctx = getcontext()
    return (ctx.prec, ctx.rounding, ctx.Emin, ctx.Emax, ctx.capitals, ctx.clamp,
            sorted(item.__name__ for item, enabled in ctx.traps.items() if enabled))


def projection(operation, inputs, deps):
    """Audited dependencies of the specific current owning handlers.

    A producer may change irrelevant fields without waking downstream cells.
    The original independent verifier still sees all relevant original inputs.
    Never project source acquisition, independent verification or delivery.
    """
    if operation == "normalize":
        return [decimal_policy(), inputs["rows"]]
    if operation == "total":
        return [decimal_policy(), [r["amount"] for r in deps["normalize"]["result"]["valid"]]]
    if operation == "quality":
        normalized = deps["normalize"]["result"]
        return [normalized["errors"], [[r["row"], r["item"]] for r in normalized["valid"]]]
    if operation == "predict":
        return [decimal_policy(), inputs["target"], deps["validate_history"]["result"]["rows"]]
    raise ValueError("Not a qualified research cell")


class Episode:
    """One sequential revision series, never a process-wide or cross-owner cache.

    Only the immediately preceding successful revision is retained. Failures
    invalidate that state; no exception, unfinished task or side effect is cached.
    The harness owns lifetime and injects only the canonical, pinned graph.
    """
    def __init__(self, template, *, adaptive):
        if template == forecast_workflow.TEMPLATE:
            self.graph = forecast_workflow.tasks()
            self.cells = FORECAST
        elif template in ("tabular-reconciliation.v1", "row-validation.v1"):
            self.graph = operational_workflows.workflow_tasks("Reconcile tabular totals")
            self.cells = TABULAR
        else:
            raise ValueError("Unknown research workflow")
        self.template = template
        self.adaptive = adaptive
        self._previous = {}
        self._gate = Lock()
        self.last = {}
        self.revisions = 0

    def clear(self):
        self._previous.clear()

    def __call__(self, tasks, handlers, inputs, **kwargs):
        if tasks != self.graph or set(handlers) != {t.operation for t in self.graph}:
            raise ValueError("Research wrapper requires exact canonical graph")
        if not self._gate.acquire(blocking=False):
            raise RuntimeError("Research episode is sequential only")
        try:
            if self.template == forecast_workflow.TEMPLATE and inputs["request"]["source_mode"] != "supplied_snapshot":
                raise ValueError("Research only permits supplied historical snapshots")
            return self._run(tasks, handlers, inputs, **kwargs)
        finally:
            self._gate.release()

    def _run(self, tasks, handlers, inputs, **kwargs):
        previous, pending = self._previous, {}
        stats = {}

        def wrap(operation, handler):
            def observed(task, selected, deps):
                started = time.thread_time_ns()
                executed = True
                hit = False
                key = None
                try:
                    if self.adaptive and operation in self.cells:
                        key = canonical(projection(operation, selected, deps))
                        if len(key) > MAX_CELL_BYTES:
                            key = None
                        entry = previous.get(operation)
                        if key is not None and entry is not None and key == entry[0]:
                            result = json.loads(entry[1])
                            executed, hit = False, True
                        else:
                            result = handler(task, selected, deps)
                        if key is not None:
                            raw = entry[1] if hit else canonical(result)
                            if len(key) + len(raw) <= MAX_CELL_BYTES:
                                pending[operation] = (key, raw)
                    else:
                        result = handler(task, selected, deps)
                    return result
                finally:
                    stats[operation] = {
                        "executed": executed, "hit": hit,
                        "thread_cpu_ns": time.thread_time_ns() - started,
                    }
            return observed

        try:
            result = execute(tasks, {k: wrap(k, v) for k, v in handlers.items()}, inputs, **kwargs)
            self._previous = pending if result["status"] == "COMPLETED" else {}
            return result
        except BaseException:
            self.clear()
            raise
        finally:
            self.revisions += 1
            self.last = deepcopy(stats)

    @property
    def retained_bytes(self):
        return sum(len(key) + len(value) for key, value in self._previous.values())


# Predeclared before the measured run. Per-family decision, not averages that
# hide regressions in cold/changed-heavy workloads.
GATES = {
    "exact_outcome_and_report_parity": 1.0,
    "fresh_required_handler_and_artifact_rate": 1.0,
    "minimum_eligible_handler_reduction": 0.25,
    "maximum_total_process_cpu_ratio": 0.90,
    "maximum_p95_request_wall_ratio": 1.10,
    "maximum_changed_request_cpu_ratio": 1.10,
}
