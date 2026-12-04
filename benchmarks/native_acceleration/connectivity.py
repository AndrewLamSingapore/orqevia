"""Synthetic benchmark for the stationary-law strong-connectivity gate.

Compares the former predicate to the actual candidate predicate. No model
inference, private data, network, native extension or hardware tuning.
"""

from __future__ import annotations

import json
import platform
import statistics
import time

from app.pif.core import _irreducible


def baseline(matrix):
    size = len(matrix)
    for start in range(size):
        reachable = {start}
        for _ in range(size):
            if len(reachable) == size:
                break
            reachable.update(j for i in tuple(reachable) for j, p in enumerate(matrix[i]) if p > 0)
        if len(reachable) != size:
            return False
    return True


def fixture(size, topology):
    if topology == "dense":
        return tuple(tuple(1 / size for _ in range(size)) for _ in range(size))
    if topology == "cycle":
        return tuple(tuple(float(j == (i + 1) % size) for j in range(size)) for i in range(size))
    return tuple(tuple(float(i == j) for j in range(size)) for i in range(size))


def measure(function, matrix):
    durations = []
    for _ in range(7):
        start = time.perf_counter_ns()
        function(matrix)
        durations.append(time.perf_counter_ns() - start)
    return statistics.median(durations)


def main():
    rows = []
    for size in (8, 24, 48):
        for topology in ("dense", "cycle", "reducible"):
            matrix = fixture(size, topology)
            assert baseline(matrix) == _irreducible(matrix)
            old = measure(baseline, matrix)
            new = measure(_irreducible, matrix)
            rows.append(
                {
                    "states": size,
                    "topology": topology,
                    "baseline_median_ns": old,
                    "candidate_median_ns": new,
                    "baseline_over_candidate": round(old / new, 3),
                }
            )
    print(
        json.dumps(
            {"scope": "SYNTHETIC_CONNECTIVITY_PREDICATE_ONLY", "python": platform.python_version(), "cases": rows},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
