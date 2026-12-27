"""Research-only immutable revision ablation on the existing cellular kernel.

Keep the owning solver and the previous graph algorithm. Initial contracts are
validated by normalize_problem; changed input domains are validated by that
same contract on a bounded projection. Exact full serialized size is tracked
incrementally, including widening. Unchanged tuple data is structurally shared.
Compare both fresh AND adaptive kernels with identical snapshot optimization.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass, replace
import gzip
from hashlib import sha256
import json
from pathlib import Path
import platform
import random
import subprocess
import time
import tracemalloc

from app.hyper_inference.hybrid_constraints import normalize_problem
from research.adaptive_cellular_constraints import CellEpisode, MAX_REVISION, _summary
from research.cellular_constraints import valid_witness, oracle

METHODS = ("existing", "legacy_fresh", "legacy_adaptive", "immutable_fresh", "immutable_adaptive")
SEEDS = (65537, 104729, 130363)
BUDGETS = (16, 10000)
REPETITIONS = 3
MAX_SERIALIZED = 8192


@dataclass(frozen=True)
class RevisionSnapshot:
    revision: int
    variables: tuple
    constraints: tuple
    domains: tuple
    serialized_lengths: tuple
    encoded_bytes: int

    @classmethod
    def from_validated(cls, problem):
        variables = tuple(problem["variables"])
        domains = tuple(tuple(problem["domains"][v]) for v in variables)
        return cls(0, variables, tuple((c["type"], tuple(c["vars"])) for c in problem["constraints"]),
                   domains, tuple(len(json.dumps(v)) for v in domains), len(json.dumps(problem)))

    def update(self, revision, updates):
        if type(updates) is not dict or not updates.keys() <= set(self.variables):
            raise ValueError("invalid update keys")
        changed = {}
        event = {}
        domains, lengths = list(self.domains), list(self.serialized_lengths)
        total = self.encoded_bytes
        for index, var in enumerate(self.variables):
            if var not in updates:
                continue
            raw = updates[var]
            if type(raw) is not list or len(raw) > 32:
                raise ValueError("invalid integer domain")
            values = tuple(raw)
            # Exact type guard precedes equality: bool/float/int equality
            # cannot masquerade as an unchanged previously validated tuple.
            if all(type(value) is int for value in values) and values == self.domains[index]:
                event[var] = self.domains[index]
            else:
                changed[var] = (index, list(values))
        if changed:
            # Reuse canonical validation for every genuinely new domain value.
            projection = normalize_problem({"variables": list(changed),
                                           "domains": {v: pair[1] for v, pair in changed.items()},
                                           "constraints": []})
            for var, (index, _) in changed.items():
                value = tuple(projection["domains"][var])
                event[var] = value
                length = len(json.dumps(value))
                total += length - lengths[index]
                lengths[index], domains[index] = length, value
        if total > MAX_SERIALIZED:
            raise ValueError("problem exceeds input budget")
        if not changed:
            snapshot = replace(self, revision=revision)
        else:
            snapshot = replace(self, revision=revision, domains=tuple(domains),
                               serialized_lengths=tuple(lengths), encoded_bytes=total)
        return snapshot, tuple(sorted(event.items()))


def _clone_result(record):
    """Detached result. Unknown schema falls back to a complete deep copy."""
    if (type(record) is not dict or set(record) != {"revision", "answer", "domains", "metrics"}
            or type(record["revision"]) is not int):
        return deepcopy(record)
    answer, domains, metrics = record["answer"], record["domains"], record["metrics"]
    if (not all(type(item) is dict for item in (answer, domains, metrics))
            or not {"assignment", "trace"} <= answer.keys()
            or any(type(key) is not str for key in answer)):
        return deepcopy(record)
    # The exact current solver returns scalar fields plus assignment and trace.
    # Any unfamiliar nested field must take the general safe copy path.
    if (any(type(value) not in (str, bool, int, type(None)) for key, value in answer.items()
            if key not in ("assignment", "trace"))
            or any(type(key) is not str or type(values) is not list
                   or any(type(v) is not int for v in values) for key, values in domains.items())
            or any(type(key) is not str or type(v) not in (int, bool) for key, v in metrics.items())):
        return deepcopy(record)
    assignment, trace = answer.get("assignment"), answer.get("trace")
    if (assignment is not None and (type(assignment) is not dict or
                                    any(type(k) is not str or type(v) is not int for k, v in assignment.items()))
            or type(trace) is not list or any(type(v) is not str for v in trace)):
        return deepcopy(record)
    return {"revision": record["revision"],
            "answer": {**answer, "assignment": None if assignment is None else assignment.copy(), "trace": trace.copy()},
            "domains": {key: values.copy() for key, values in domains.items()}, "metrics": metrics.copy()}


class ImmutableCellEpisode(CellEpisode):
    """Reuse the previous worklist, solver, result validation and commit path."""
    def __init__(self, problem, method, budget, **kwargs):
        super().__init__(problem, method, budget, **kwargs)
        self._snapshot = RevisionSnapshot.from_validated(self._problem)

    @property
    def snapshot(self):
        # Frozen recursive tuples contain only validated primitive values.
        return self._snapshot

    @property
    def result(self):
        return _clone_result(self._last)

    def apply(self, revision, updates):
        if type(revision) is not int or not 1 <= revision <= MAX_REVISION:
            raise ValueError("invalid revision")
        if revision not in (self._revision, self._revision + 1):
            raise ValueError("stale or skipped revision")
        prepared, event = self._snapshot.update(revision, updates)
        if revision == self._revision:
            if event != self._last_event:
                raise ValueError("conflicting replay")
            result = self.result
            result["metrics"] = self._zero_metrics(replayed=True)
            return result
        # The static graph remains inside the owning episode. Only changed
        # domain lists are materialized; no externally owned list is retained.
        previous = self._snapshot
        domain_lists = self._problem["domains"].copy()
        for index, var in enumerate(prepared.variables):
            if prepared.domains[index] is not previous.domains[index]:
                domain_lists[var] = list(prepared.domains[index])
        tentative = {**self._problem, "domains": domain_lists}
        self._advance(revision, event, tentative)
        self._snapshot = prepared
        return self.result


def _session(problem, method, budget):
    if method == "existing":
        return CellEpisode(problem, "existing", budget)
    kernel = "fresh_worklist" if method.endswith("fresh") else "adaptive"
    if method.startswith("immutable"):
        return ImmutableCellEpisode(problem, kernel, budget)
    return CellEpisode(problem, kernel, budget)


def episodes():
    """Fresh authorship/seeds; sparse larger graphs remain exhaustive-oracle tractable."""
    for seed in SEEDS:
        rng = random.Random(seed)
        for iteration in range(2):
            for family in ("pairs", "ordered_islands", "linked_path", "nary", "mixed_islands"):
                n = 12 if family == "pairs" else 8
                vs = [f"cell{i}" for i in range(n)]
                domains = {v: list(range(2 if n == 12 else 3)) for v in vs}
                if family == "pairs":
                    constraints = [{"type": rng.choice(("eq", "neq")), "vars": vs[i:i+2]} for i in range(0, n, 2)]
                elif family == "ordered_islands":
                    constraints = [{"type": "lt", "vars": [vs[i], vs[i+1]]} for i in (0, 1, 3, 4, 6)]
                elif family == "linked_path":
                    constraints = [{"type": rng.choice(("eq", "neq")), "vars": [a, b]} for a, b in zip(vs, vs[1:])]
                elif family == "nary":
                    constraints = [{"type": "eq" if iteration else "neq", "vars": vs[:3]},
                                   {"type": "eq", "vars": vs[3:6]}, {"type": "neq", "vars": vs[6:]}]
                else:
                    constraints = [{"type": rng.choice(("eq", "neq", "lt")), "vars": rng.sample(group, 2)}
                                   for group in (vs[:4], vs[4:]) for _ in range(3)]
                for domain in domains.values():
                    rng.shuffle(domain)
                rng.shuffle(constraints)
                first, last, middle = vs[0], vs[-1], vs[n//2]
                narrow = [rng.choice(domains[first])]
                another = [rng.choice(domains[last])]
                yield family, f"{seed}-{iteration}-{family}", {
                    "variables": vs, "domains": domains, "constraints": constraints
                }, [
                    ("noop", {}), ("narrow", {first: narrow}), ("repeat", {first: narrow}),
                    ("other_cell", {last: another}), ("widen", {first: domains[first]}),
                    ("contradiction", {last: []}), ("recover", {last: domains[last]}),
                    ("reorder", {first: list(reversed(domains[first]))}),
                    ("replace", {first: [9]}), ("restore_all", deepcopy(domains)),
                    ("paired_update", {first: narrow, last: another}),
                    ("middle_update", {middle: [rng.choice(domains[middle])]}),
                    ("restore_all", deepcopy(domains)), ("noop", {}),
                ]


def independent_support(problem):
    """Independent component oracle: exhaustive each constraint-connected island.

    A global solution exists iff every component has a solution. Once all
    components are satisfiable, every locally supported value extends to a
    global solution. No candidate edge construction or pruning is used.
    """
    remaining = set(problem["variables"])
    support = {}
    while remaining:
        component = {min(remaining)}
        while True:
            additions = {v for c in problem["constraints"] if component.intersection(c["vars"]) for v in c["vars"]}
            if additions <= component:
                break
            component.update(additions)
        remaining.difference_update(component)
        keys = [v for v in problem["variables"] if v in component]
        subproblem = {"variables": keys, "domains": {v: problem["domains"][v] for v in keys},
                      "constraints": [c for c in problem["constraints"] if set(c["vars"]) <= component]}
        witnesses = oracle(subproblem)
        if not witnesses:
            return False, {}
        support.update({v: {w[v] for w in witnesses} for v in keys})
    return True, support


def _truth(problem, events):
    snapshot = deepcopy(problem)
    sat, support = independent_support(snapshot)
    yield "initial", snapshot, sat, support
    for kind, update in events:
        snapshot = {**snapshot, "domains": {**snapshot["domains"], **update}}
        sat, support = independent_support(snapshot)
        yield kind, snapshot, sat, support


def evaluate():
    entries = list(episodes())
    truth = {key: list(_truth(problem, events)) for _, key, problem, events in entries}
    parity = 0
    for _, key, problem, events in entries:
        sessions = [_session(problem, method, 10000) for method in METHODS[1:]]
        for rev, (_, snapshot, sat, support) in enumerate(truth[key]):
            if rev:
                for session in sessions:
                    session.apply(rev, events[rev-1][1])
            results = [session.result for session in sessions]
            assert all(result["domains"] == results[0]["domains"] for result in results), "fixed point/order mismatch"
            assert all(result["answer"] == results[0]["answer"] for result in results), "answer parity mismatch"
            for result in results:
                assert result["metrics"]["converged"]
                assert all(values <= set(result["domains"][v]) for v, values in support.items()), "lost witness support"
                assert result["answer"]["status"] == ("SAT" if sat else "UNSAT")
                parity += 1
            for session in sessions[-2:]:
                assert session.snapshot.encoded_bytes == len(json.dumps(snapshot)), "full size accounting mismatch"

    rows = []
    for budget in BUDGETS:
        for repetition in range(REPETITIONS):
            for episode_index, (family, key, problem, events) in enumerate(entries):
                offset = (repetition + episode_index) % len(METHODS)
                for method in METHODS[offset:] + METHODS[:offset]:
                    for rev, (kind, snapshot, sat, _) in enumerate(truth[key]):
                        cpu_start, wall_start = time.process_time_ns(), time.perf_counter_ns()
                        if not rev:
                            session = _session(problem, method, budget)
                            result = session.result
                        else:
                            result = session.apply(rev, events[rev-1][1])
                        wall_ns, cpu_ns = time.perf_counter_ns() - wall_start, time.process_time_ns() - cpu_start
                        status = result["answer"]["status"]
                        expected = "SAT" if sat else "UNSAT"
                        correct = status == expected and (status != "SAT" or valid_witness(snapshot, result["answer"]["assignment"]))
                        rows.append({"budget": budget, "repeat": repetition, "episode": key, "family": family,
                                     "revision": rev, "event": kind, "method": method, "status": status,
                                     "expected": expected, "correct": correct, "wall_ns": wall_ns,
                                     "cpu_ns": cpu_ns, **result["metrics"]})
    results = {str(b): {m: _summary([r for r in rows if r["budget"] == b and r["method"] == m])
                        for m in METHODS} for b in BUDGETS}
    changed = {str(b): {m: _summary([r for r in rows if r["budget"] == b and r["method"] == m
                                    and r["revision"] > 0 and r["changed_cells"] > 0])
                        for m in METHODS} for b in BUDGETS}
    memory = {}
    for method in METHODS:
        peaks = []
        for family in sorted({x[0] for x in entries}):
            _, _, problem, events = next(x for x in entries if x[0] == family)
            tracemalloc.start()
            try:
                session = _session(problem, method, 10000)
                for rev, (_, update) in enumerate(events, 1):
                    session.apply(rev, update)
                peaks.append(tracemalloc.get_traced_memory()[1])
            finally:
                tracemalloc.stop()
        memory[method] = {"episodes": len(peaks), "max_traced_bytes": max(peaks)}
    high, low = results["10000"], results["16"]
    a, f, old, existing = [high[m] for m in ("immutable_adaptive", "immutable_fresh", "legacy_adaptive", "existing")]
    la, lf, le = [low[m] for m in ("immutable_adaptive", "immutable_fresh", "existing")]
    gates = {
        "zero_false_definite_and_fixed_point_parity": all(v["false_definite"] == 0 for g in results.values() for v in g.values()),
        "full_budget_complete": all(v["definite_correct"] == v["samples"] for v in high.values()),
        "low_budget_same_coverage_as_equally_optimized_fresh": la["definite_correct"] == lf["definite_correct"],
        "no_repeat_edge_or_solver_work": all(r["edge_visits"] == r["solver_calls"] == 0
                                             for r in rows if r["revision"] and r["changed_cells"] == 0),
        "adaptive_changed_edges_at_most_80pct_immutable_fresh": changed["10000"]["immutable_adaptive"]["edge_visits"]
        <= .8 * changed["10000"]["immutable_fresh"]["edge_visits"],
        "immutable_adaptive_total_cpu_at_most_85pct_legacy_adaptive": a["cpu"]["total_ms"] <= .85 * old["cpu"]["total_ms"],
        "immutable_adaptive_total_cpu_at_most_90pct_immutable_fresh": a["cpu"]["total_ms"] <= .9 * f["cpu"]["total_ms"],
        "immutable_adaptive_p95_at_most_110pct_immutable_fresh": a["cpu"]["p95_us"] <= 1.1 * f["cpu"]["p95_us"],
        "immutable_adaptive_total_cpu_at_most_110pct_existing": a["cpu"]["total_ms"] <= 1.1 * existing["cpu"]["total_ms"],
        "low_budget_coverage_gain_at_least_10pp_existing": la["definite_correct"] - le["definite_correct"] >= .1 * le["samples"],
        "low_budget_cpu_per_correct_at_most_90pct_existing": la["cpu_per_correct_us"] <= .9 * le["cpu_per_correct_us"],
    }
    report = {"schema": "orqevia.immutable_cellular_constraints.v3",
              "research_parent": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
              "source_sha256": {str(p): sha256(p.read_bytes()).hexdigest() for p in
                                (Path(__file__).relative_to(Path.cwd()), Path("research/adaptive_cellular_constraints.py"),
                                 Path("research/cellular_constraints.py"), Path("app/hyper_inference/hybrid_constraints.py"),
                                 Path("app/hyper_inference/engines.py"))},
              "python": platform.python_version(), "platform": platform.platform(), "seeds": SEEDS,
              "repetitions": REPETITIONS, "episodes": len(entries), "snapshots": sum(map(len, truth.values())),
              "unique_serialized_snapshots": len({json.dumps(snap, sort_keys=True) for group in truth.values() for _, snap, _, _ in group}),
              "fixed_point_and_support_checks": parity, "timed_evaluations": len(rows),
              "results": results, "changed_events": changed, "memory": memory,
              "gates": gates, "decision": "RESEARCH_ONLY" if all(gates.values()) else "HOLD",
              "production_verified": False, "model_gateway_supplied": False,
              "limitations": ["Authored synthetic temporal episodes, not blind external domains; repetitions are correlated.",
                              "Same solver-node budgets; total/p95 measured CPU are not a hard equal time or energy cap.",
                              "Traced allocation samples are not process RSS; no live authorization, deployment or general AI claim."]}
    return report, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path)
    args = parser.parse_args()
    summary, rows = evaluate()
    if args.raw:
        args.raw.write_bytes(gzip.compress(json.dumps(rows, separators=(",", ":"), allow_nan=False).encode(), mtime=0))
        summary["raw_sha256"] = sha256(args.raw.read_bytes()).hexdigest()
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
