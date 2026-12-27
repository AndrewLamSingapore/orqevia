# Graph-cellular constraint propagation — 27 December 2026

**Decision: HOLD (research only).** No new coordinator, production dispatch,
model, provider, service, activation, or STATUS.md promotion.

Base: `87822683a457530b4d1c1807e27f42f0ccf6e1b2` (canonical ORQEVIA main).
[Benchmark source](../cellular_constraints.py) and [measured receipt](cellular_constraint_ablation_20261227.json).
The benchmark source SHA-256 in the receipt was fixed before the first measured run.

## Hypothesis and design

A finite-domain integer variable is a cell. A local directed edge only removes
values that have lost support in its neighbour's domain. Synchronous updates
read the previous round; the conventional comparator instead requeues only
affected edges. Both are bounded and use the same local reduction rules.
Equality and all-different are represented as pairwise constraints; local
consistency is not a general satisfiability proof. Both use the existing ORQEVIA
constraint solver for final decisions; no model or network gateway is supplied.
SAT witnesses are independently checked against the original problem. An
exhaustive oracle checks the authored fixture truth and all satisfying
assignments survive pruning.

## Measured result

207 unique serialized synthetic inputs (six families, three seeds; not 207
independent semantic families), five rotated-order repetitions, two node
budgets, three methods: 6,210 timed evaluations. 414 witness-preservation
checks. No false definite answers observed. Separate 13 research regression
tests and 76 existing constraint/inference regression tests passed, plus
281 subtests. Python 3.12 test dependencies installed in an isolated venv;
pip check passed.

| Method | Correct at 16 search nodes | Correct at 10,000 search nodes | Full-budget p95 CPU | Full-budget edge visits |
|---|---:|---:|---:|---:|
| Existing solver | 485/1035 | 1035/1035 | 1,480.116 µs | 0 |
| Cellular rounds | 930/1035 | 1035/1035 | 1,799.230 µs | 32,830 |
| Worklist | 930/1035 | 1035/1035 | 1,606.411 µs | 17,015 |

Cellular rounds improve constrained-budget coverage by 43 percentage points
but fail both prespecified full-budget p95 CPU non-regression gates. Worklist
achieves identical fixed points and coverage with 48.2% fewer edge visits.
At low budget the candidate also uses more CPU time than the existing solver.
A search-node budget is not an equal wall-clock, CPU or energy budget;
propagation work is separate and is included in measured timings.

The receipt preserves the first measured aggregate and per-family results;
individual repeated timing rows were not retained. The harness deterministically
regenerates the fixtures, but exact timings depend on runtime. Traced allocation
samples are not total process RSS. No external independent semantic validation,
general intelligence, energy saving, live host or production evidence.

## Reproduce

From the owning checkout using its test dependencies and isolated data directory:

```bash
export ORQEVIA_DATA_DIR="$(mktemp -d)"
export ORQEVIA_COMPUTE_QUEUE_DB="$ORQEVIA_DATA_DIR/queue.db"
export ORQEVIA_OTEL_ENABLED=0
python -B -m pytest -q tests/test_cellular_constraints_research.py
python -B -m research.cellular_constraints
```

Retain the negative outcome. If a later experiment is warranted, freeze a
new independently authored fixture set and compare selective event-driven
propagation against the existing solver on comparable CPU/time budgets.
Do not alter these gates retrospectively or integrate this research as a
second orchestration engine.
