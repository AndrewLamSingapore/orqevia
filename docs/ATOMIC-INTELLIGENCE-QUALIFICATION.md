# Atomic intelligence — qualification register (12 December 2026)

Status: research and source qualification, not deployed capability. This register
supplements, never replaces [STATUS](../STATUS.md), the existing [model selection
policy](MODEL-SELECTION-POLICY.md), and [neural evidence archive](../research/evidence/README.md).
ABEX and DELL remain parked; no new inference service, model download on an owner host,
cloud inference, automatic activation, or production deployment is authorized here.

## Definition and objective

An atom is one bounded capability with a versioned input/output contract, an owning
implementation, explicit unsupported-input behavior and an independently testable oracle.
An atom need not be neural. Optimize useful verified results per resource unit, not model
count, nominal parameter count or the appearance of multi-agent consensus. Preserve
21 existing logical agent roles; do not create one process/model per agent or a second router.

## Existing evidence and admission decisions

| Candidate | Observed evidence | Decision / blocker |
| --- | --- | --- |
| SQL/Python exact operations | #745; explicit SHA-256, JSON formatting/validation and keyed SQL lookup | Prefer when sufficient; no arbitrary prose routing claim |
| 4-parameter nonlinear calibration | #719; test MAE 0.098932 vs 0.104037 interpolation; 10% improvement gate failed | HOLD; no physical sensor data |
| 78-parameter linear classifier | #729; abstains on all scenes | REJECT for this task |
| 119/467-parameter nonlinear classifiers | #729; 512/512 scenes per seed, three seeds, exact faster deterministic oracle | Research only; no practical advantage |
| 119-parameter FP32/INT8 portability | #732; 3072/3072 decisions; raw weights 476/119 bytes | Research only; no resident-memory or blind evaluation |
| 119-parameter OOD guard | #734; known controls 120/120 and unsupported 672/672 rejected | Research only; guard originally evaluated separately from portable decoder |
| 1188/10372/76676-parameter GRU | #724; all failed | REJECT for contextual binding |
| 1B/4B historical capability profiles | Existing capability router and #747 read-only assessment | HOLD dispatch until exact current digest and comparable task evidence |
| 12B deep model | Existing role; historical narrow evidence and scheduling failure | Preserve role; verify task-specific competence and current runtime |
| 10 repository neural peers | 90 directed synthetic paths, repeated shared fixtures | Research transport only; no native general semantic interoperability |

The original portable warm medians were about 104 us PyTorch, 15.3 us FP32,
15.1 us INT8, 9.4 us deterministic. The old INT8 JSON envelope was 819–820 bytes.
A strengthened envelope changes serialization cost; do not relabel historical
numbers as current results. Parameter bytes exclude interpreter, runtime state,
working memory, cache, input/output framing and loading.

## Implementation and visibility

Reuse `app/deterministic_ops.py`, `app/capability_router.py`,
`app/model_registry.py`, `app/mlp_fabric.py`, `app/resource_guardian.py`,
`app/compute_ledger.py` and existing research scripts. MLP approvals already
require independently verified receipts; do not fake token budgets in the
language-model registry. The existing provider catalogue and queue remain
authoritative. Research packages are data-only and never execution authority.

P5.1 inventory: bounded initial register above, not an exhaustive capability count.
P5.2 candidate: portable metadata digest, schema validation, malformed-input guard
and combined FP32/INT8 parity/OOD evidence in existing hosted workflow. Preserve raw
and guarded reports; package hash is integrity, not authenticity. Rejected
packages and failed experiments remain visible. No training artifact promoted.
P5.3 onward remain gated on actual evidence, not a schedule.

## Required promotion gates (prospective)

1. Specify capability and scope; compare exact rules, SQL, statistical/lookup and
   neural candidates on identical eligible inputs. Include strongest non-neural control.
2. Freeze acceptance criteria before held-out data; independently authored evaluation,
   disjoint semantic families and multiple seeds. Report unique cases, false accepts,
   abstention coverage, calibration, uncertainty and group regressions separately.
3. Require no critical false accepts on the registered test corpus; this is not
   proof of zero real-world risk. Distinguish unknown from neutral. Fail closed
   for invalid, stale, out-of-scope, unsupported or mismatched input.
4. Compare equivalent end-to-end accuracy/coverage and measured cold/warm p50/p95,
   CPU-seconds, peak RSS, serialized bytes, actual residency, throughput and
   available energy measurements. Include routing, guard, serialization, queue,
   load/unload and fallback overhead. Unknown measurements stay unknown.
5. Bind source revision, model/artifact digest, tokenizer/preprocessing, task
   schema, dataset splits, comparator, runner/runtime, options, versions and
   raw result receipt. Authenticate provenance independently. Retain failures.
6. Choose smallest *qualified* atom only when there is demonstrated task benefit.
   No numerical improvement target is retroactively adjusted. On comparable
   quality choose non-dominated resource cost; if exact deterministic satisfies
   the task, use it. Otherwise abstain or follow existing approved escalation.
7. Test owner-scoped authorization, data residency, finite resource budgets,
   recovery, stale model rejection, rollback and negative domain boundaries.
   Demand-driven residency must reuse existing guardian and queue with measured
   admission; no new process per atom or unverified model warmup.
8. Activation requires existing independent approval and exact live qualification;
   no research receipt, CI success, parameter count or consensus grants authority.

## Ten repository boundaries

| Repository | First atom candidates / permitted evidence |
| --- | --- |
| ORQEVIA | Exact operations, bounded intent routing, selective inference; owner-only data |
| THE PORTAL | Retrieval ranking and structured evidence comparison; no automatic fact promotion |
| VELYQUA | Synthetic calibration/anomaly scoring first; no physical care/control advice from fixtures |
| Living Worlds | Deterministic simulation and bounded game decisions; campaign isolation |
| Sky Tablet | Numerical hypothesis and structural review; no scientific validation claims |
| Maxwell | Fictional workload prediction and deterministic optimization; no commercial policy |
| Authority Engine | Deterministic evidence classification and quarantine; no automatic publication |
| VELYQUA Website | Read-only public projections; no model service or duplicate store |
| Lam Flask Portfolio | Fictional offline educational fixtures; no coursework/private record ingestion |
| Portfolio Control | Versioned contracts, independently reproduced qualification; no new runtime |

Existing logical source identities and event v1 allowlist remain unchanged.
The MVE-001 synthetic workflow and independent domain qualification are separate
from live interoperability. All current production performance, model residency,
energy and physical acceptance are NOT MEASURED in this register.

## Reproduction and audit

- Existing portable research: `python -I -B research/micro_portable_inference.py`
  with the pinned CPU research dependency from its existing workflow.
- Existing calibration: `python -B -m scripts.benchmark_tiny_calibration`.
- Preserve actual CI run IDs and exact heads in PR history. Never report pending
  results as passes. Historical evidence is linked in the research archive.


## Exact atom footprint candidate — 16 December 2026

The existing deterministic operations cache retains only results whose Python
object size is at most 4096 bytes. Larger results are returned unchanged and
not retained. At the default 128 entries, retained result objects are bounded
by 512 KiB, excluding keys, dictionary overhead, transient allocations and
process RSS. SHA-256 cache misses reuse the digest already calculated for the
key; JSON validation and formatting both reject overflow to non-finite floats.
The dispatch path no longer imports the unused local class binding. Regression
tests cover these changes. No runtime memory, latency, energy or independent
benchmark improvement is claimed before measurement. No model or research
artifact is promoted; historical negative results remain evidence.

## Capability evidence integrity candidate — 19 December 2026

Three off-host false-ready fixtures reproduced coercion of string capability
lists, duplicate JSON keys erasing failed-capability evidence, and truthy
non-boolean in-memory availability with a string-valued capability set.
The existing read-only assessment now proposes reuse of the bounded strict
JSON atom and exact identity, label, set and observation validation; no new
router, model, or authority is introduced. On current canonical historical
profiles, 432 paired decisions preserved the existing fastest qualified route,
local pressure behavior, observed/configured tag intersection, deterministic
schema-verification fallback and denial state. A separate 52-case malformed
evidence/metadata matrix failed closed. Warm synthetic CPU assessment medians
were 1.985 µs before and 4.608 µs after (10 alternating 10,000-call trials);
this is an observed validation cost, not a model latency, memory, energy,
production readiness or savings claim. #1056 merged at
`d2f4d3da7cc450e4ca39550c1499b5e9c7b59d32`; all five observed PR and post-merge
workflows passed. Actual live qualification remains outstanding. Preserve
historical failed capabilities.

## Maximum-lean / per-atom qualification batch — 19 December 2026

Owner direction: qualify each existing intelligence atom for measurable accuracy,
reliability, resource efficiency and explicit failure boundaries. Do not equate
a capability, agent or Fabric count with passed atoms. Use the existing owning
implementation, qualified exact comparator, canonical CI, and this register.
Each scoped result must expose its numerator/denominator, known failure cases,
resource measurement and unmeasured conditions. A source fixture does not
qualify production, a real model, provider cost, or a general reasoning skill.
No new router, scheduler, model, service, registry or execution grant.

Baseline: canonical `e1201fe8cdbcda399d71b415916bec7818a83f41` (the MVP terminal
handoff merge). Off-host CPython 3.12.16, isolated exact source, no network/model
calls except in-process stub method invocations. CPU timings are synthetic,
not host workload promises; p50/p95 below are warm CPU microseconds per call
unless otherwise specified. Tests are first-party independent expected-result
predicates, not an independent external certification process.

### Exact and structured atoms

The strict JSON decoder previously UTF-8 encoded text a second time after
the exact-operation input validator already established its byte budget.
The candidate shares the decoder behind the unchanged public bounded parser;
validated built-in strings/bytes take the direct private decoding path,
while subclasses retain the old public validation path. Encoding detection
for binary JSON, Unicode text semantics, cache mode separation, 2 MB and
64-container bounds, duplicate-key/non-finite/malformed rejection, original
errors and cache metrics are retained.

Isolated paired source matrix: **1,286/1,286** valid JSON operation/input pairs
(128 seeded objects, five encodings, two operations, plus six limit pairs;
stateless/cold-cache/cache-hit paths), **105/105** negative API/input comparisons
(70 exact-operation and 35 direct parser cases, same error type/message),
130/130 SHA inputs, 15/15 flat-schema expected cases and seven retrieval checks.

| Atom / bounded oracle | Result | Resource evidence and explicit boundary |
| --- | --- | --- |
| SHA-256 | 130/130 known/standard-library digest inputs | 64 B: 0.877/0.975 µs; bytes only, max 2 MB; no model/cache admission |
| Strict JSON / validation | Valid and negative matrix above | 2 MB / depth 64; malformed, duplicate, nonfinite and ambiguous text encoding rejected |
| JSON formatting | Same valid and negative matrix | Byte-exact pretty-print contract, not semantic repair |
| Flat typed object | 15/15 | 3-field 3.407/3.853 µs; not general JSON Schema; bool is not int |
| Fresh file retrieval | 4/4 | 7 B 62.760/243.767 µs; path escape and stale digest rejected |
| Artifact retrieval | 2/2 | 7 B 153.575/547.192 µs; tampering rejected; hash is not authenticity |
| Canonical registry retrieval | 1/1 | 853.988/2883.847 µs; fresh bytes/digest; not live agent qualification |
| Exact weighted decision | 128/128 integer fixtures incl. 12 ties; 8/8 malformed requests rejected | 56.435/121.392 µs; supplied scores/weights only; decimal/rational scope remains existing contract |
| Last-observation evaluation | 15/15 known linear-series MAE/prediction oracles, 5/5 invalid/insufficient cases | 8.554/15.393 µs; fixture MAE 0–9; evaluation arithmetic, not actual predictive skill. HOLD duplicate/noncanonical temporal identity: duplicate timestamp accepted by existing implementation. |

Paired timing recipe: 21 alternating baseline/candidate CPU-time batch trials,
18,000 calls for the small text, 220 for the 20,000-Han-character input, 25 for
the 240,000-Han-character input. For cache misses alternate two distinct
equal-size JSON objects with a one-entry cache. The ~720,008-byte text gave
native validation p50 1415.916 → 941.735 µs, p95 1954.935 → 1220.624 µs;
cache-miss p50 2399.342 → 1523.280 µs, p95 3332.053 → 2047.852 µs.
Large native format p50 3188.589 → 2399.011 µs, p95 5093.078 → 4297.164 µs.
Tracemalloc peak for one large cache miss 1,440,287 → 1,202,468 traced Python
bytes (about 16.5% less, not RSS). Small native validation 4.914 → 4.799 µs;
small cache-hit 1.788 → 1.840 µs; direct public parser 3.512 → 3.586 µs
(second trial set). Small-route differences are not a uniform speedup; first
trial set also showed noise/regression on small formatting and a medium-miss
outlier. No production latency, thermal, energy, model-residency or cost claim.

### All twelve registered advisory reasoning engines

Existing `ENGINE_SPECS` was reconciled exactly to the fixture matrix. The
candidate extends the existing Hyper-Inference regression with 269 cases and
one missing-required-input rejection per engine. All 269 expected-result
predicates passed off-host; no result granted authority. Timing was eight
repetitions per case, reported as per-call CPU p50/p95. These are bounded
functional observations, not an external model-competence certificate.

| Existing engine | Expected cases passed | CPU p50/p95 µs | Scope / failure boundary |
| --- | ---: | ---: | --- |
| deductive | 6/6 | 10.806/12.292 | Formal rule validity; no verified facts without evidence |
| inductive | 27/27 | 11.665/29.908 | Known/unknown and counterexamples counted; no calibrated generalization |
| abductive | 9/9 | 13.027/39.384 | Supplied-hypothesis heuristic; ties underdetermined; no diagnosis certification |
| causal | 5/5 | 10.862/11.597 | Supplied graph reachability only; no real causal inference |
| Bayesian | 25/25 | 10.523/11.340 | Supplied priors/likelihoods; zero-probability evidence undefined; HOLD boolean prior coercion |
| probabilistic | 9/9 | 11.934/31.919 | Explicit finite descriptive values; no calibrated prediction |
| analogical | 5/5 | 11.504/12.381 | Explicit feature scoring, not semantic analogy |
| counterfactual | 12/12 | 10.345/13.250 | Direct assignment only; other effects are not established |
| temporal | 11/11 | 12.056/14.358 | Integer event times and order graph; missing time remains unknown; cycles/violations negative |
| spatial | 21/21 | 12.122/13.440 | Supplied coordinates/radius, not geographic evidence |
| constraint | 129/129 | 23.972/103.180 | 128 exhaustive finite-domain comparators and budget exhaustion UNKNOWN; no model UNSAT proof |
| meta | 10/10 | 11.947/13.016 | Explicit gain/cost heuristic, no authority; HOLD truthy non-boolean availability |

### Semantic routing and proposal safety

The existing 24 hand-labelled lexical-routing evaluator gave **4/24 exact
matches** when applied to the exact isolated source definitions (not the
whole runtime); lexical hints are not generally qualified semantic intent.
The opt-in semantic shadow accepted three false-classified fixtures: string
taxonomy permitting a one-character substring, duplicate taxonomy, duplicate
JSON labels erasing invalid evidence. The candidate rejects malformed taxonomy
before the gateway and reuses the exact strict parser for returned JSON.
67/67 valid stub proposals (empty, 11 single and 55 pairs) retained result
and request parity, 14/14 invalid taxonomies made zero gateway calls and 16/16
invalid-output/transport cases abstained without fallback; three prior false
classifications were reproduced. Lexical p50/p95 84.823/172.193 µs; semantic
fixture contract path 11.054/18.571 µs excludes any model computation. No
claim of semantic accuracy, actual model latency, activation or authority.

### Remaining qualification

12 engine contracts have bounded synthetic evidence above; all remaining
channels, tools, PIF/MEL, embedding/retrieval quality, Academy, model profiles,
physical services, independent agents and external product/financial outcomes
retain their actual evidence status. Use their existing definitions and
acceptance oracles, not a new parallel inventory. Prior failed research remains
failed, insufficient evidence remains HOLD. Known follow-ups: Bayesian
non-boolean numeric typing, meta availability type, forecasting timestamp
identity, independently authored multilingual semantic holdout, and per-atom
real resource and failure-boundary qualification. No keyword fitting to the
24-case diagnostic and no live model promotion without the required evidence.
