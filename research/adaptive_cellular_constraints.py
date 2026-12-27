"""Research-only, revision-bound, event-driven constraint cells.

Reuse the previous graph-cellular local rules and ORQEVIA's existing exact
solver. A fixed graph is scoped to one in-memory episode; no dispatch authority,
persistence, cross-owner cache, model gateway, network, or production activation.
Run the paired qualification with python -B -m research.adaptive_cellular_constraints.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
from copy import deepcopy
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import random
import statistics
import subprocess
import time
import tracemalloc

from app.hyper_inference.hybrid_constraints import normalize_problem, solve
from research.cellular_constraints import ARC_BUDGET, _arcs, _restrict, oracle, valid_witness

METHODS = ("existing", "fresh_worklist", "adaptive")
SEEDS = (4099, 7919, 12289)
BUDGETS = (16, 10000)
REPETITIONS = 3
MAX_REVISION = 10000


class CellEpisode:
    """One graph, one search budget, one monotonically revised source snapshot.

    All methods use identical input validation, no-op and last-result replay
    behavior. The fresh comparator precompiles the graph once, but starts its
    worklist from original domains on every changed snapshot.
    """
    def __init__(self, problem, method, budget, *, arc_budget=ARC_BUDGET):
        if (method not in METHODS or type(budget) is not int or not 1 <= budget <= 10000
                or type(arc_budget) is not int or not 1 <= arc_budget <= ARC_BUDGET):
            raise ValueError("invalid method or budget")
        self._method, self._budget, self._arc_budget = method, budget, arc_budget
        self._problem = normalize_problem(problem)
        self._arcs = _arcs(self._problem) if method != "existing" else ()
        self._dependants = defaultdict(list)
        adjacency = defaultdict(set)
        for arc in self._arcs:
            target, source, _ = arc
            self._dependants[source].append(arc)
            adjacency[source].add(target)
            adjacency[target].add(source)
        self._component = {}
        for var in self._problem["variables"]:
            if var in self._component:
                continue
            component, pending = {var}, [var]
            while pending:
                for neighbor in adjacency[pending.pop()] - component:
                    component.add(neighbor)
                    pending.append(neighbor)
            for member in component:
                self._component[member] = frozenset(component)
        self._revision = -1
        self._last_event = None
        self._state = None
        self._last = None
        self._advance(0, {}, self._problem)

    @property
    def result(self):
        return deepcopy(self._last)

    def apply(self, revision, updates):
        """Reject stale, skipped, conflicting, malformed or oversized revisions."""
        if type(revision) is not int or not 1 <= revision <= MAX_REVISION:
            raise ValueError("invalid revision")
        if type(updates) is not dict or not updates.keys() <= self._problem["domains"].keys():
            raise ValueError("invalid update keys")
        # Use the existing strict schema on a complete tentative authoritative
        # snapshot. The previous committed state remains untouched on rejection.
        tentative = {**self._problem, "domains": {**self._problem["domains"], **updates}}
        tentative = normalize_problem(tentative)
        event = tuple((key, tuple(tentative["domains"][key])) for key in sorted(updates))
        if revision == self._revision:
            if event != self._last_event:
                raise ValueError("conflicting replay")
            result = self.result
            result["metrics"] = self._zero_metrics(replayed=True)
            return result
        if revision != self._revision + 1:
            raise ValueError("stale or skipped revision")
        self._advance(revision, event, tentative)
        return self.result

    def _zero_metrics(self, *, replayed=False):
        return {"edge_visits": 0, "triggered_edges": 0, "reset_cells": 0,
                "changed_cells": 0, "solver_calls": 0, "search_nodes": 0,
                "converged": self._last["metrics"]["converged"], "replayed": replayed}

    def _worklist(self, state, initial):
        queue = deque(sorted(initial))
        queued = set(queue)
        visits = 0
        while queue and visits < self._arc_budget:
            arc = queue.popleft()
            queued.remove(arc)
            target, source, op = arc
            reduced = _restrict(state[target], state[source], op)
            visits += 1
            if reduced != state[target]:
                state[target] = reduced
                for next_arc in self._dependants[target]:
                    if next_arc not in queued:
                        queue.append(next_arc)
                        queued.add(next_arc)
        return visits, not queue

    def _advance(self, revision, event, problem):
        current = {var: tuple(values) for var, values in problem["domains"].items()}
        old = {var: tuple(values) for var, values in self._problem["domains"].items()}
        changed = {var for var in current if current[var] != old[var]}
        if self._last is not None and not changed:
            result = self.result
            result["revision"] = revision
            result["metrics"] = self._zero_metrics()
            self._revision, self._last_event, self._last = revision, event, result
            return

        reset, pending = set(), set()
        if self._method == "existing":
            state, converged, visits = current.copy(), True, 0
        elif (self._state is None or self._method == "fresh_worklist"
              or not self._last["metrics"]["converged"]):
            # A partial previous round cannot certify a fixed point. Rebase
            # from the authoritative input rather than carrying stale pruning.
            state = current.copy()
            reset, pending = set(current), set(self._arcs)
            visits, converged = self._worklist(state, pending)
        else:
            state = self._state.copy()
            # Widening/replacement may restore values all across a connected
            # component; reset only those components from authoritative inputs.
            for var in changed:
                if not set(current[var]) <= set(old[var]):
                    reset.update(self._component[var])
            for var in reset:
                state[var] = current[var]
            pending.update(arc for arc in self._arcs if arc[0] in reset)
            for var in changed - reset:
                previous = state[var]
                allowed = set(previous)
                state[var] = tuple(value for value in current[var] if value in allowed)
                # A mere ordering change updates witness search order, but
                # cannot affect a neighbour's set of supported values.
                if set(state[var]) != allowed:
                    pending.update(self._dependants[var])
            visits, converged = self._worklist(state, pending)

        reduced = {**problem, "domains": {var: list(values) for var, values in state.items()}}
        if self._last is not None and state == self._state:
            answer, calls, nodes = deepcopy(self._last["answer"]), 0, 0
        else:
            answer = solve(reduced, task_id="offline-adaptive-cell", agent_permissions={"reason.advisory"},
                           max_nodes=self._budget)
            calls = 1
            nodes = next((int(item.split("=")[1]) for item in answer["trace"]
                          if item.startswith("visited=")), 0)
        if answer["status"] == "SAT" and not valid_witness(problem, answer["assignment"]):
            raise AssertionError("invalid witness against current authoritative snapshot")
        if answer["grants_authority"] or answer["production_verified"]:
            raise AssertionError("unexpected authority or production claim")
        result = {"revision": revision, "answer": answer, "domains": reduced["domains"],
                  "metrics": {"edge_visits": visits, "triggered_edges": len(pending), "reset_cells": len(reset),
                              "changed_cells": len(changed), "solver_calls": calls, "search_nodes": nodes,
                              "converged": converged, "replayed": False}}
        # Commit together only after validation and final solver acceptance.
        self._problem, self._state, self._revision = problem, state, revision
        self._last_event, self._last = event, result


def episodes():
    """Fresh deterministic synthetic temporal fixtures, not externally blind data."""
    for seed in SEEDS:
        rng = random.Random(seed)
        for iteration in range(3):
            for family in ("islands", "ordered", "cycle", "nary", "mixed"):
                n = 5 if family == "ordered" else 6
                variables = [f"v{i}" for i in range(n)]
                domains = {var: list(range(5 if family == "ordered" else 4)) for var in variables}
                if family == "islands":
                    edges = [(0, 1), (1, 2), (3, 4), (4, 5)]
                    constraints = [{"type": "eq", "vars": [variables[a], variables[b]]} for a, b in edges]
                elif family == "ordered":
                    constraints = [{"type": "lt", "vars": [a, b]} for a, b in zip(variables, variables[1:])]
                elif family == "cycle":
                    constraints = [{"type": "neq", "vars": [a, b]} for a, b in
                                   zip(variables, variables[1:] + variables[:1])]
                    domains = {var: [0, 1, 2] for var in variables}
                elif family == "nary":
                    constraints = [{"type": "neq" if iteration % 2 else "eq", "vars": variables[:3]},
                                   {"type": "eq", "vars": variables[3:]}]
                else:
                    constraints = [{"type": rng.choice(("eq", "neq", "lt")), "vars": rng.sample(variables, 2)}
                                   for _ in range(6)]
                    domains = {var: rng.sample(range(4), rng.randint(2, 4)) for var in variables}
                for domain in domains.values():
                    rng.shuffle(domain)
                rng.shuffle(constraints)
                first, second = variables[0], variables[-1]
                narrow = [rng.choice(domains[first])]
                another = [rng.choice(domains[second])]
                yield family, f"{seed}-{iteration}-{family}", {
                    "variables": variables, "domains": domains, "constraints": constraints,
                }, [
                    ("noop", {}), ("narrow", {first: narrow}), ("repeat", {first: narrow}),
                    ("other_cell", {second: another}), ("widen", {first: domains[first]}),
                    ("contradiction", {second: []}), ("recover", {second: domains[second]}),
                    ("reorder", {first: list(reversed(domains[first]))}),
                    ("replace", {first: [9]}), ("restore_all", deepcopy(domains)),
                    ("paired_update", {first: narrow, second: another}), ("noop", {}),
                ]


def _snapshots(problem, events):
    snapshot = deepcopy(problem)
    yield "initial", snapshot, oracle(snapshot)
    for kind, updates in events:
        snapshot = {**snapshot, "domains": {**snapshot["domains"], **updates}}
        yield kind, snapshot, oracle(snapshot)


def _timing(values):
    values = sorted(values)
    return {"p50_us": round(statistics.median(values) / 1000, 3),
            "p95_us": round(values[math.ceil(.95 * len(values)) - 1] / 1000, 3),
            "total_ms": round(sum(values) / 1_000_000, 3)}


def _summary(rows):
    correct = sum(row["correct"] for row in rows)
    total_cpu = sum(row["cpu_ns"] for row in rows)
    return {"samples": len(rows), "definite_correct": correct,
            "false_definite": sum(not row["correct"] and row["status"] != "UNKNOWN" for row in rows),
            "unknown": sum(row["status"] == "UNKNOWN" for row in rows),
            "edge_visits": sum(row["edge_visits"] for row in rows),
            "reset_cells": sum(row["reset_cells"] for row in rows),
            "solver_calls": sum(row["solver_calls"] for row in rows),
            "search_nodes": sum(row["search_nodes"] for row in rows),
            "cpu_per_correct_us": round(total_cpu / max(correct, 1) / 1000, 3),
            "cpu": _timing([row["cpu_ns"] for row in rows]), "wall": _timing([row["wall_ns"] for row in rows])}


def evaluate():
    entries = list(episodes())
    truth = {key: list(_snapshots(problem, events)) for _, key, problem, events in entries}
    preservation = 0
    for _, key, problem, events in entries:
        fresh = CellEpisode(problem, "fresh_worklist", 10000)
        adaptive = CellEpisode(problem, "adaptive", 10000)
        for revision, (_, snapshot, witnesses) in enumerate(truth[key]):
            if revision:
                fresh.apply(revision, events[revision-1][1])
                adaptive.apply(revision, events[revision-1][1])
            for result in (fresh.result, adaptive.result):
                assert result["metrics"]["converged"], "unexpected budget exhaustion"
                assert all(all(w[v] in result["domains"][v] for v in snapshot["variables"]) for w in witnesses)
                preservation += 1
            assert fresh.result["domains"] == adaptive.result["domains"], "fixed point/order mismatch"

    rows = []
    for budget in BUDGETS:
        for repetition in range(REPETITIONS):
            for episode_index, (family, key, problem, events) in enumerate(entries):
                offset = (repetition + episode_index) % len(METHODS)
                order = METHODS[offset:] + METHODS[:offset]
                for method in order:
                    for revision, (kind, snapshot, witnesses) in enumerate(truth[key]):
                        cpu_start, wall_start = time.process_time_ns(), time.perf_counter_ns()
                        if revision == 0:
                            session = CellEpisode(problem, method, budget)
                            result = session.result
                        else:
                            result = session.apply(revision, events[revision-1][1])
                        wall_ns, cpu_ns = time.perf_counter_ns() - wall_start, time.process_time_ns() - cpu_start
                        status = result["answer"]["status"]
                        expected = "SAT" if witnesses else "UNSAT"
                        correct = status == expected and (status != "SAT" or valid_witness(snapshot, result["answer"]["assignment"]))
                        rows.append({"budget": budget, "repeat": repetition, "episode": key, "family": family,
                                     "revision": revision, "event": kind, "method": method, "status": status,
                                     "expected": expected, "correct": correct, "cpu_ns": cpu_ns, "wall_ns": wall_ns,
                                     **result["metrics"]})
    results = {str(budget): {method: _summary([r for r in rows if r["budget"] == budget and r["method"] == method])
                            for method in METHODS} for budget in BUDGETS}
    changed = {str(budget): {method: _summary([r for r in rows if r["budget"] == budget and r["method"] == method
                                              and r["revision"] > 0 and r["changed_cells"] > 0])
                             for method in METHODS} for budget in BUDGETS}
    events_summary = {event: {str(budget): {method: _summary([r for r in rows if r["budget"] == budget
                                                             and r["method"] == method and r["event"] == event])
                                            for method in METHODS} for budget in BUDGETS}
                      for event in sorted({r["event"] for r in rows})}
    # Separate allocation measurement: not included in CPU timings.
    memory = {}
    for method in METHODS:
        peaks = []
        for family in sorted({entry[0] for entry in entries}):
            _, _, problem, events = next(entry for entry in entries if entry[0] == family)
            tracemalloc.start()
            try:
                session = CellEpisode(problem, method, 10000)
                for revision, (_, updates) in enumerate(events, start=1):
                    session.apply(revision, updates)
                peaks.append(tracemalloc.get_traced_memory()[1])
            finally:
                tracemalloc.stop()
        memory[method] = {"episode_samples": len(peaks), "max_traced_bytes": max(peaks)}

    low, high = results["16"], results["10000"]
    a, f, b = high["adaptive"], high["fresh_worklist"], high["existing"]
    la, lf, lb = low["adaptive"], low["fresh_worklist"], low["existing"]
    # Frozen before measured execution. Search-node counts are not equal
    # CPU budgets; compare coverage, full-budget total/p95 CPU and useful
    # definite answers per measured CPU unit as separate gates.
    gates = {
        "zero_false_definite_all_methods": all(v["false_definite"] == 0 for g in results.values() for v in g.values()),
        "all_full_budget_exact": all(v["definite_correct"] == v["samples"] for v in high.values()),
        "same_low_budget_coverage_as_fresh": la["definite_correct"] == lf["definite_correct"],
        "no_work_on_unchanged_snapshot": all(r["edge_visits"] == r["solver_calls"] == 0
                                             for r in rows if r["revision"] > 0 and r["changed_cells"] == 0),
        "adaptive_changed_edge_visits_at_most_80pct_fresh": changed["10000"]["adaptive"]["edge_visits"]
        <= .8 * changed["10000"]["fresh_worklist"]["edge_visits"],
        "adaptive_full_total_cpu_at_most_90pct_fresh": a["cpu"]["total_ms"] <= .9 * f["cpu"]["total_ms"],
        "adaptive_full_p95_cpu_at_most_110pct_fresh": a["cpu"]["p95_us"] <= 1.1 * f["cpu"]["p95_us"],
        "adaptive_full_total_cpu_at_most_110pct_existing": a["cpu"]["total_ms"] <= 1.1 * b["cpu"]["total_ms"],
        "low_budget_coverage_gain_at_least_10pp_existing": la["definite_correct"] - lb["definite_correct"] >= .1 * lb["samples"],
        "low_budget_cpu_per_correct_at_most_90pct_existing": la["cpu_per_correct_us"] <= .9 * lb["cpu_per_correct_us"],
    }
    summary = {"schema": "orqevia.adaptive_cellular_constraints.v2",
               "research_parent": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
               "source_sha256": {str(path): sha256(path.read_bytes()).hexdigest() for path in
                                 (Path(__file__).relative_to(Path.cwd()), Path("research/cellular_constraints.py"),
                                  Path("app/hyper_inference/hybrid_constraints.py"), Path("app/hyper_inference/engines.py"))},
               "python": platform.python_version(), "platform": platform.platform(),
               "seeds": SEEDS, "repetitions": REPETITIONS, "arc_budget": ARC_BUDGET,
               "episodes": len(entries), "temporal_snapshots": sum(map(len, truth.values())),
               "unique_serialized_snapshots": len({json.dumps(snapshot, sort_keys=True) for group in truth.values()
                                                   for _, snapshot, _ in group}),
               "witness_preservation_and_fixed_point_checks": preservation, "timed_evaluations": len(rows),
               "results": results, "changed_events": changed, "by_event": events_summary, "memory": memory,
               "gates": gates, "decision": "RESEARCH_ONLY" if all(gates.values()) else "HOLD",
               "model_gateway_supplied": False, "production_verified": False,
               "limitations": ["Authored synthetic finite-domain temporal episodes, not independent semantic validation.",
                               "Revisions and repeated measurements are correlated, not independent tasks.",
                               "Total and p95 CPU are observed; no identical hard CPU-time cap, energy or total RSS measurement.",
                               "No cross-tenant scope, network, host activation, runtime deployment or general intelligence claim."]}
    return summary, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, help="Write deterministic gzip-compressed per-event observations.")
    args = parser.parse_args()
    summary, rows = evaluate()
    if args.raw:
        payload = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
        args.raw.write_bytes(gzip.compress(payload, mtime=0))
        summary["raw_sha256"] = sha256(args.raw.read_bytes()).hexdigest()
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
