# Immutable validated revisions — paired cellular ablation, 27 December 2026

**Decision: HOLD for cellular production adoption; retain immutable-state
optimization as a research candidate.** Parent:
`bf2a8d1d0dc567120ad21549cf516d2cb89e2f85`.
The [previous temporal experiment](adaptive_cellular_constraints_20261227.md)
remains unchanged. No new coordinator, runtime, provider, deployment, host
access or STATUS promotion.

## Mechanism and parity

A frozen revision uses the same immutable graph contract and structurally
shares unchanged integer-domain tuples. The existing canonical normalizer
validates the initial contract and all genuinely new domain values through a
bounded projection. Type checks prevent numerically equal booleans/floats from
bypassing canonical validation. The full original 8192-byte canonical JSON
limit is maintained using exact per-domain serialized length deltas; initial
graph and other domains cannot change through the revision interface.

The previous CellEpisode worklist, original-problem witness checks, revision
semantics, bounded exact solver and transactional failure behavior are reused,
not reimplemented. The detached-copy fast path copies known scalar and nested
integer/string fields; unfamiliar mutable content takes a full deep-copy
fallback. The immutable view is episode scoped, not a cross-owner or security
boundary against arbitrary in-process Python code. There is no persisted
cache or network service.

Crucially, **both** fresh and adaptive worklists receive the same immutable
optimization. Against a legacy and equally optimized comparator, this avoids
attributing generic copying/validation improvements to cellular interaction.

## Frozen benchmark result

30 fresh authored episodes, five families with 8–12 cells, three new seeds;
450 temporal snapshots (240 serialized-unique inputs), three repetitions,
two solver-node caps, five methods: 13,500 timed observations. Independent
exhaustive component oracle, 1,800 fixed-point and witness-support checks,
full serialized-size parity. No incorrect definitive decisions observed.
All 124 related tests passed (16 immutable, 19 adaptive, 13 original cellular,
76 existing inference/constraint) plus 281 subtests.

| Method | Correct at 16 nodes | Correct at 10,000 nodes | Total full-budget CPU | Full p95 CPU | Changed-event edges |
|---|---:|---:|---:|---:|---:|
| Existing solver | 867/1350 | 1350/1350 | 463.823 ms | 868.956 µs | 0 |
| Legacy fresh | 1230/1350 | 1350/1350 | 387.176 ms | 593.188 µs | 15960 |
| Legacy adaptive | 1230/1350 | 1350/1350 | 397.249 ms | 644.187 µs | 5709 |
| Immutable fresh | 1230/1350 | 1350/1350 | 327.446 ms | 527.594 µs | 15960 |
| Immutable adaptive | 1230/1350 | 1350/1350 | 339.238 ms | 542.064 µs | 5709 |

Immutable adaptive reduced full CPU by 26.9% vs existing, 14.6% vs legacy
adaptive, and changed-event edges by 64.2% vs immutable fresh. Immutable fresh used 15.4% less full-budget CPU than legacy fresh; immutable
adaptive used 3.6% more full-budget CPU than immutable fresh. Correctness and
coverage were identical among the four worklists.

Nine of eleven predeclared gates passed. **Failed:** at least 15% full-budget
total CPU reduction vs legacy adaptive and at least 10% vs equally optimized
fresh. The thresholds remain unchanged. The lower solver-node-budget
coverage improved from 64.2% existing to 91.1% immutable adaptive, with
29.3% lower measured CPU per correct result. Solver-node limits are not equal
hard CPU deadlines, and high/low budget observations remain separate.

[Detailed receipt](immutable_cellular_constraints_20261227.json) and
[raw gzip observations](immutable_cellular_constraints_20261227.raw.json.gz)
retain exact source hashes, seeds, timings, statuses, counts, memory samples
and gates. SHA-256 and raw aggregate counts, CPU and edge totals were verified.
Temporal observations/repetitions are correlated and fixtures are authored,
not blind external product workloads. Traced allocation peaks do not represent
total runtime RSS; no live energy or general intelligence claims.

## Reproduce

```bash
export ORQEVIA_DATA_DIR="$(mktemp -d)"
export ORQEVIA_COMPUTE_QUEUE_DB="$ORQEVIA_DATA_DIR/queue.db"
export ORQEVIA_OTEL_ENABLED=0
python -B -m pytest -q tests/test_immutable_cellular_constraints_research.py
python -B -m research.immutable_cellular_constraints --raw /tmp/immutable-cellular-raw.json.gz
```

## Engineering decision

Retain the immutable-state principle and the existing exact solver. Prefer
the simpler optimized fresh worklist unless independently authored or actual
authorized sparse graph workloads establish a genuine incremental advantage.
Do not promote the research layer, relax the input contract, remove witness
checks, or add a second orchestration engine to chase benchmark gates.
