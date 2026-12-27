# Selective cellular intelligence — actual operational workflow qualification (27 Dec 2026)

**Decision: HOLD. No workload family qualifies for production integration.** This is
a source-level/off-host controlled experiment against actual existing ORQEVIA
operational workflows, not a new scheduler, production runtime, external
verification or accepted independent-product delivery.

## Source and authority

Canonical ORQEVIA main observed at
`87822683a457530b4d1c1807e27f42f0ccf6e1b2`; research parent
`b3338d914abbd0099a06061bfb46db6d5108a51f`. The owning DAG, handlers,
authentication, verifier, action executor and artifact factory were unchanged.
Exact source SHA-256 values and environment are in the JSON summary.
Existing `/api/workflows/objectives` router was mounted with FastAPI TestClient
and actual `authenticate_owner` using a disposable local fixture token;
no live credentials or physical host access. Data directories were disposable.
No external network retrieval, inference or provider activation. This does not
exercise production HTTPS, deployment, real customer traffic, or the full
production shell. #548 (independent Studio construction delivery) remains open.

## Experiment

- Tabular reconciliation (2 and 1,000 rows), inconsistent-row validation
  (changed-heavy), and historical forecast (existing 1991–2025 supplied
  snapshot fixture in `tests/test_forecast_workflow.py`). Controlled edits,
  replay, expected-total changes, equivalent invalid rows, changes in
  names/amounts, historical provenance/order/values and forecast horizon,
  invalid history and recovery. Edits are qualification fixtures, not actual
  user traffic or a newly verified historical data source.
- Existing `workflow_engine.execute` always performs canonical dependency
  scheduling and the owning action executor; only the narrow, audited pure
  handler body may reuse a prior result on exact relevant projection equality.
  Normalize retains exact typed JSON rows plus decimal policy; total consumes
  amounts and decimal policy; quality consumes row identities and error codes;
  prediction consumes accepted historical rows, target and decimal policy.
  No external acquisition, history validation, verification or delivery is
  reusable. The tabular 'deliver' step independently checks arithmetic and
  quality. The forecast verifier independently reproduces rational arithmetic.
  Every completed run creates a fresh artifact and reads it back.
- One immediately preceding completed revision per explicitly scoped series,
  bounded to 512,000 serialized key+value bytes per eligible cell. JSON bytes
  compared directly, not hash-only or loose numeric equality. No global or
  persistent cache. Failed execution clears the episode. Research-only
  instrumentation records exact handler execution/hits separately; ordinary
  workflow action-ledger entries alone do NOT prove the underlying pure body
  was freshly executed. Do not deploy these test wrappers or monkey patches.
- Five sequential paired repetitions with alternating variant order, fresh
  disposable store for each run series, ten revision requests per family,
  200 paired revisions / 400 actual route invocations. Baseline invokes the
  unmodified handlers (same measurement wrapper, no caching); independent
  tests compare baseline/adaptive against unwrapped route outcomes for all
  three templates. Request wall measured to HTTP response; process CPU and
  durable wall measured through the actual asynchronous ledger flush. Independent
  harness artifact retrieval and semantic comparison occur outside timing.
  Exact output parity excludes generated run/receipt IDs, timestamps, timing
  and artifact raw hashes that depend on unique run IDs; actual hash and
  ownership validation are checked separately on every receipt.
- Predeclared per-family gates: 100% semantic outcome/report parity and fresh
  mandatory handlers/artifact delivery; >=25% eligible pure-handler reduction;
  >=10% lower total process CPU; p95 request wall and cold/changed-request CPU
  no more than 10% worse. Changed group excludes replay, expected-only,
  source-metadata and row-order events. No post-result adjustment.

## Results

| Family | Eligible bodies fresh → adaptive | CPU fresh → adaptive (ms) | p95 request wall fresh → adaptive (ms) | Gates |
|---|---:|---:|---:|---:|
| Reconcile 2 rows | 150 → 70 (-53.3%) | 1021.53 → 967.81 (-5.3%) | 26.28 → 25.19 | 5/6 |
| Reconcile 1,000 rows | 150 → 70 (-53.3%) | 3469.90 → 3749.16 (+8.0%) | 95.26 → 128.81 | 3/6 |
| Validate rows, changed-heavy | 150 → 150 (0%) | 915.90 → 928.85 (+1.4%) | 29.00 → 22.17 | 4/6 |
| Historical forecast | 45 → 20 (-55.6%) | 978.80 → 1175.69 (+20.1%) | 33.27 → 66.94 | 3/6 |

- 200/200 exact paired outcome/report fingerprints; 195 fresh artifact receipts
  per variant (390 actual hash-checked, unique artifacts); five invalid-history
  executions per variant correctly block downstream delivery.
- Each variant: 40 validation PASS, 155 completed but validation FAIL, five
  unavailable after blocked execution. The 45 completed forecast runs in each
  variant retain historical qualification FAIL. No external attestation, accepted
  operational outcome, future accuracy or action authority is established.
- Total eligible handler executions 495 → 310 (-37.4%); total measured process
  CPU 6386.13 → 6821.51 ms (+6.8%). The small table's apparent improvement does
  not meet the predeclared CPU threshold; repetitions vary substantially.
- Baseline eligible-handler thread CPU as fraction of total measured process
  CPU: 0.36% (2 rows), 7.11% (1,000 rows), 0.39% (changed-heavy), 1.89%
  (forecast). Under these workloads even eliminating all measured eligible
  producer body CPU cannot alone deliver the required 10% overall saving,
  absent other improvements. In 1,000-row reconciliation the eligible
  bodies plus reuse machinery cost 246.68 → 339.46 ms; forecast prediction
  18.45 → 18.52 ms. Serialization, dependency projection and decoding are
  real costs. Timing is noisy single-environment evidence, not a precise
  production CPU estimate; no causal attribution of whole-request variance.
- All 3,340 actual workflow journal records were checked for sequence and linked
  SHA-256; no dropped records. This is local journal integrity, not Authority
  Engine attestation.
- Focused tests: 12 cases, including unauthorized/malformed scope, changes
  in typed input, independent rejection of deliberately corrupted reuse,
  persistent readback failure (bounded retry, no re-creation), clearing
  state after failure, forecast gate preservation, and direct unwrapped
  route equivalence. Twelve selected regression files: **185 passed,
  19 subtests passed**, one dependency deprecation warning. Not full repo
  regression or deployment validation.

## Decision and next engineering direction

Keep the existing plain DAG as default for these workflows. Do not add
cellular state, event storage, coordinator, production cache, or skip authorization,
verification or delivery to meet a benchmark. The useful architectural result
is selective applicability: relevancy-based invalidation works, but an
eligible local computation needs to be expensive enough relative to overhead
and end-to-end delivery to justify reuse. For a 10% total CPU gate, require
a measured avoidable fraction above 10% even before cache overhead and hit
rate. Analyze and qualify actual high-cost deterministic workflow stages
or existing source-versioned knowledge reuse with measured repeated work
instead of another broad synthetic cellular benchmark. Preserve #548 and
owner acceptance as separate priorities.

## Reproduction

From clean candidate repository root, use the existing pinned environment,
no live credentials and a disposable `ORQEVIA_DATA_DIR`:

```sh
python -m pytest -q tests/test_product_cellular_workflows_research.py
python -m research.product_cellular_workflow_benchmark /tmp/product-cellular.json
```

Raw measurements: `product_cellular_workflows_20261227.raw.json.gz`.
Summary, gates, source digests, raw and uncompressed SHA-256, per-repetition
ratios and outcome counts: `product_cellular_workflows_20261227.json`.
The raw file contains only measurements, operation names and fixture/report
hashes; no user data, tokens, private host details or live credentials.
