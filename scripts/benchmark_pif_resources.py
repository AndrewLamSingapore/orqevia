"""Offline paired resource benchmark; no production performance claim."""
import json
import platform
import statistics
import time
import tracemalloc

from app.pif.core import estimate_markov, simulate


def measure(model, retain):
    start = time.process_time_ns()
    result = simulate(model, "a", steps=30, samples=2000, seed=42, retain_trajectories=retain)
    elapsed = time.process_time_ns() - start
    tracemalloc.start()
    try:
        simulate(model, "a", steps=30, samples=2000, seed=42, retain_trajectories=retain)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return elapsed, peak, result["final_distribution"]


def main():
    model = estimate_markov([], states=("a", "b", "c"))
    results = {True: [], False: []}
    for retain in (True, False):
        measure(model, retain)
    for index in range(7):
        order = (True, False) if index % 2 == 0 else (False, True)
        for retain in order:
            results[retain].append(measure(model, retain))
    assert all(row[2] == results[True][0][2] for rows in results.values() for row in rows)
    print(json.dumps({
        "python": platform.python_version(),
        "platform": platform.platform(),
        "samples": 2000,
        "steps": 30,
        "repetitions": 7,
        "modes": {
            str(retain): {
                "cpu_ns_median": statistics.median(row[0] for row in rows),
                "traced_peak_bytes_median": statistics.median(row[1] for row in rows),
                "cpu_ns_trials": [row[0] for row in rows],
                "traced_peak_bytes_trials": [row[1] for row in rows],
            }
            for retain, rows in results.items()
        },
    }, indent=2))


if __name__ == "__main__":
    main()
