# Adaptive event-driven intelligence cells — temporal ablation, 27 December 2026

**Decision: HOLD — reproducible research prototype, not a production capability.**
Parent: `bba3148c7b7ba31ba0a7849cb4cbdf9e1509a8f9`. The previous
[round-based experiment](cellular_constraint_ablation_20261227.md) is preserved.
No new runtime, coordinator, model/provider, deployment, or STATUS promotion.

## Mechanism

A cell owns a finite domain conditioned by validated neighboring domains.
A fixed graph belongs to one in-memory, revision-bound episode. A narrowing
update removes values and requeues only affected edges. An unchanged snapshot
does no edge or exact-solver work; an exactly repeated last revision is replayed
without execution. Invalid, skipped, stale and conflicting revisions are
rejected. Widening or replacement restores authoritative inputs in affected
connected components, then propagates again; partial prior propagation is
rebased instead of treating an unfinished fixed point as certified. A mere
ordering change cannot invalidate neighbors' sets of supported values.
Revisions commit atomically after validation and solver success. SAT witnesses
are checked against the original revised problem. Identical reduced problems
reuse the same bounded solver result. No long-lived, cross-owner, or
cross-process cache is authorized or implemented.

## Paired measured outcome

45 synthetic episodes, five families, three new seeds; 585 temporal snapshots
(315 distinct serialized inputs), three repetitions, two node caps and three
methods: 10,530 measured evaluations. 1,170 witness-preservation/fixed-point
checks. 108 tests passed (19 adaptive, 13 previous research, 76 existing
inference/constraint), plus 281 subtests. Zero incorrect definite decisions
observed. No model gateway supplied. Network-denial regression passed.

| Method | Correct at 16 nodes | Full-budget correct | Full total CPU | Full p95 CPU | Changed-event edges |
|---|---:|---:|---:|---:|---:|
| Existing solver | 897/1755 | 1755/1755 | 675.727 ms | 1195.722 µs | 0 |
| Fresh worklist | 1629/1755 | 1755/1755 | 484.930 ms | 687.151 µs | 18447 |
| Adaptive cells | 1629/1755 | 1755/1755 | 483.731 ms | 749.688 µs | 9615 |

All methods use the same input validation, result isolation, identical-snapshot
reuse and bounded existing solver; the fresh worklist also precompiles the graph
and uses the same edge reduction rule. Adaptive cells reduce changed-event
edge visits by 47.9% and changed-event cell resets by 66.6% vs fresh worklist.
They reduce full total CPU by 28.4% vs existing solver, but by only 0.25% vs
fresh worklist; full-budget adaptive p95 CPU is 9.1% higher than fresh.
At restricted search budget, adaptive produces a correct definite answer
for 92.8% of observations vs 51.1% existing; CPU per correct answer
is 361.819 µs vs 651.532 µs (44.5% lower). This is not a fixed CPU-time budget:
propagation work is separately counted and included in the measured CPU time.

Nine of ten frozen gates passed. **Failed:** adaptive total full-budget CPU
must be at most 90% of fresh worklist. No threshold was moved after measurement.
Separate exploratory cProfile diagnostics on one complete pass per method
showed adaptive worklist cumulative time 0.014 s vs fresh 0.023 s; copying
(~0.111 s) and normalization (~0.107 s) remained substantial. Cumulative
profile times overlap and are instrumented, not treated as ordinary benchmark
timings. Do not weaken validation or isolation to meet the gate.

The [summary receipt](adaptive_cellular_constraints_20261227.json) includes
source digests, all gates, event summaries and allocation samples.
The [gzip raw observation archive](adaptive_cellular_constraints_20261227.raw.json.gz)
contains all 10,530 per-event timing and outcome rows; its SHA-256 and aggregate
counts were cross-checked against the summary. Temporal revisions and repeats
are correlated; this is authored synthetic evidence, not blind external
semantic validation. Python traced allocation peaks are not process RSS.
No hard equal-CPU deadline, energy benefit, ABEX/DELL execution, general
intelligence or production qualification is established.

## Reproduce

Use the pinned Python test environment and isolated data directory:

```bash
export ORQEVIA_DATA_DIR="$(mktemp -d)"
export ORQEVIA_COMPUTE_QUEUE_DB="$ORQEVIA_DATA_DIR/queue.db"
export ORQEVIA_OTEL_ENABLED=0
python -B -m pytest -q tests/test_adaptive_cellular_constraints_research.py
python -B -m research.adaptive_cellular_constraints --raw /tmp/adaptive-cellular-raw.json.gz
```

Next research, if warranted: qualify safe immutable revision snapshots and
avoid copying unchanged validated contracts; compare a single existing
worklist implementation against incremental propagation on independently
authored sparse graph updates. Require comparable end-to-end resource and
correctness evidence without weakening authorization, provenance or isolation.
