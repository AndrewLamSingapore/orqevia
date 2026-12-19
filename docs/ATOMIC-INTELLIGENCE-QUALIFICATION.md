# Atomic intelligence — qualification register (12 December 2026)

Status: research and source qualification, not deployed capability. This register
supplements, never replaces [STATUS](../STATUS.md), the existing [model selection
policy](MODEL-SELECTION-POLICY.md), and [neural evidence archive](../research/evidence/README.md).
ABEX and DELL remain parked; no new inference service, model download on an owner host,
cloud inference, automatic activation, or production deployment is authorized here.

## Definition and objective

Qualified intelligence is ORQEVIA's architectural unit; the accepted outcome
remains its unit of value. An atom is one bounded capability with a versioned input/output contract, an owning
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


## Routing, composition and input-boundary qualification follow-up — 19 December 2026

Baseline is canonical `fb13bfc75d956d76bcf415371bddb53a46852e92` (#1058).
This follow-up closes the reproduced narrow input defects in source, not
general semantic competence or production acceptance. It uses the same owning
router, engines and forecast evaluator; no additional model, scheduler, service,
registry or execution authority.

### Route and compose

The 24-case diagnostic alone is insufficient. Added a 48-case first-party
contrast corpus (authored before the revised cues; JSON corpus SHA-256
`7e8e105b04db947b166d1119477967b08db0701a8702aed2f4cbb231a0d78619`)
spanning English/Chinese paraphrases, mixed capabilities and unrelated requests.
The initial candidate missed an inverted conditional (47/48); a general
inversion cue and a 12-case follow-up boundary corpus
(`1f37a58c8efa19e1634f9eb88c6cc38fbcba8077c87f05ce641ba9feaf6b4e0a`)
exercise explicit negation, ordinary past-perfect text and mixed clauses.
These are first-party development/regression cases, not independently authored
blind holdout data. Keep both the adverse first-pass evidence and test scope.

| Corpus | Exact label-set matches before → after | TP/FP/FN labels before → after |
| --- | ---: | --- |
| Original diagnostic | 4/24 → 24/24 | 4/0/21 → 25/0/0 |
| Contrast | 12/48 → 48/48 | 9/4/34 → 43/0/0 |
| Failure boundary | 4/12 → 12/12 | 5/5/3 → 8/0/0 |

The actual `AdaptiveInferenceRouter.route` produced all 84 expected sets,
each with the exact union of its required capabilities and bounded selected
channels. All 84 evidence-free situations escalated with verified=false,
no model or tool receipts and no external action. A typed integer constraint
route composed direct search with an independent predicate verifier; the
correct witness passed and the deliberately reversed witness failed. This
verifies a bounded mathematical composition, not an external factual outcome.
The lexical cues remain advisory; ambiguous content nouns now abstain where
no positive cue is present. The negation rule handles explicit clause-leading
directives, not arbitrary pragmatic intent, and English/Chinese cues do not
qualify other languages. Semantic shadow still has no routing authority.

Reproduce with `python -m scripts.evaluate_semantic_routing --corpus diagnostic --limit 24`,
`--corpus contrast --limit 48` and `--corpus failure_boundary --limit 12`.
Do not use `--live-local` on parked hosts; source fixture results do not establish
a real model's capability.

### Typed atoms and composed forecast boundary

| Atom | Valid oracle / parity | Invalid input rejection before → after | Boundary |
| --- | ---: | ---: | --- |
| Bayesian | 250/250 exact Fraction posterior/undefined evidence; identical result data | 24/33 → 33/33 | Exact JSON int/float, finite [0,1], observed bool; impossible evidence remains undefined |
| Meta strategy | 49/49 gain/cost availability oracles; same result data | 11/25 → 25/25 | Availability must be boolean if supplied; absent defaults true, false skips disabled strategies; finite numeric gain/cost and finite ratio |
| Last-value evaluation | 30/30 dates/UTC series; same result data | 1/15 → 15/15 | Date-only series or timezone-aware instant series (max six fractional digits); reject duplicate identities including equal UTC offsets, mixed precision, naive/unknown-offset and invalid dates; no real predictive skill |

A separate distinct-offset case corrected chronological predictions and MAE
to 8.5 (source timestamp labels retained). The existing bounded observation
API previously attempted magnitude access for weather observations; it now
selects earthquake records, exposes read/included/excluded counts, and returns
explicit unjustified status with no MAE/predictions on invalid or duplicate
time. Two direct exact endpoint-function + scratch SQLite cases passed,
including preservation of all original observations; the actual HTTP integration
test is included for canonical CI. Reject rather than deduplicate silently:
upstream must resolve coincident observations explicitly.

### Resource measurements and honest boundary

Off-host CPython 3.12.16, no provider/model calls. Nine alternating paired
process trials; 3 passes across each 84-case corpus, 2,268 timed route calls
per revision. All figures warm microseconds p50/p95. Before the empty-evidence optimization, the all-case CPU time
159.850/816.699 → 110.620/1230.969 and wall 159.119/1025.267 →
109.612/1592.355. Correctly selected channels now perform more work on some
previously missed labels, so whole-route p95 is worse, not a speedup claim.
On the 20 previously matched cases CPU 164.812/1056.543 →
108.605/1055.553, wall 163.994/1385.694 → 107.965/1501.064.
Typed constraint route CPU 121.281/152.149 → 121.788/150.485.
For each numerical atom, 23 warm 100-call batch averages per process trial:
Bayesian 11.879/30.794 → 15.765/36.141, meta 12.988/33.284 →
14.230/31.963, 20-instant forecast 9.161/28.733 → 47.648/70.454.
Stricter timestamp parsing and the type guards have measurable cost; preserve
correctness. No production latency, RAM, energy, or end-to-end business-cost
claim. To remove the observed route tail overhead, the final candidate uses the existing
synchronous generator path also for the direct + retrieval-grounded pair
when both evidence and hypotheses are empty. Both channel results and their
individual exception behavior are preserved; the independent verifier still runs.
Routes with evidence, hypotheses or additional generators retain their prior
parallel path. Comparing the pre-optimization and final candidates, 252/252
actual route result objects were byte-equivalent after excluding the generated
trace identity (84 each empty low-complexity, supplied evidence, and medium
complexity). Explicit injected channel failures retained the other channel's
result; a thread-pool guard enforces the narrow no-worker path.

Repeated the same paired timing recipe on the final candidate: all-case CPU
163.430/795.753 → 99.336/341.011, wall 162.735/878.203 → 98.656/338.979;
on previously matching cases CPU 178.731/1168.018 → 97.893/314.526,
wall 177.968/1483.376 → 97.201/312.990. Typed constraint composition CPU
117.387/186.693 → 124.494/201.586. Final numerical timings: Bayesian
11.941/24.567 → 13.696/26.661, meta 14.268/36.506 → 13.984/25.237,
20-instant forecasting 10.085/23.641 → 42.180/68.310. This removes the
reproduced empty-evidence thread overhead, not all latency regressions.
Remaining: measure comparable real whole-chain workloads and tail latency;
independent multilingual semantic holdout; exact runtime/model and downstream
composition coverage; actual independent MVP product delivery, failure and
recovery evidence. No claim of full qualification or promotion.


## Deep boundary and intelligence-route qualification — 19 December 2026

Baseline: canonical `de626901bd687438f400fbe788fca1c3b274f3df` (#1059).
All six observed PR and five post-merge workflows passed, including both
mirror-sync steps and canonical CI (7,542 test cases, 965 subtests, two skipped
and eight warnings). The following is a separate source candidate, not runtime
or production acceptance.

### Semantic context and a real objective challenge

The previous 84-case routing suite remained fully passing. A further 30-case
first-party corpus frozen before the quotation/clause change (compact UTF-8
JSON SHA-256 `00598c0d07b85bbee566d7d22836113030621bbb8accf4b93b993fd7024bef01`)
reproduced 20 incorrect label sets: quoted terms treated as instructions,
explicit negation and cross-clause false phrases. Preserve literal quotation
boundaries, clause identities, and explicitly negated directives. Match only
existing lexical cue forms; no general intent inference or model promotion.

The Owner independently suggested a job-market prediction challenge and corrected
the target year to 2027 (next year). The earlier 2037 wording was replaced;
the corrected five-case challenge was re-run against both revisions.
The actual simple request selected forecast; a multi-capability paraphrase
using "comparing" missed comparison. The source candidate normalizes common
inflections of selected existing action verbs, not arbitrary text stemming.
Follow-up tests include the original prediction, two explicit multi-capability
phrases, a further inflected phrase and a Chinese composition. These are
routing checks; they do not predict actual 2027 outcomes. The first-party
variants are not a blind holdout.

| Existing and newly authored corpus | Before → after | Label TP/FP/FN before → after |
| --- | ---: | --- |
| Diagnostic | 24/24 → 24/24 | 25/0/0 → 25/0/0 |
| Contrast | 48/48 → 48/48 | 43/0/0 → 43/0/0 |
| Failure boundary | 12/12 → 12/12 | 8/0/0 → 8/0/0 |
| Context boundary | 10/30 → 30/30 | 21/27/0 → 21/0/0 |
| 2027 job-market routing | 3/5 → 5/5 | 12/0/3 → 15/0/0 |

All **119/119** actual advisory route calls selected the expected label sets,
associated capability unions and bounded channel selections; all requests
without evidence explicitly escalated with an unverified conclusion and no
external execution or receipts. Previous 84 route result objects were
identical excluding generated trace identity. Reproduce using the existing
evaluator with `--corpus context_boundary --limit 30` and
`--corpus job_market --limit 5`. The quote rule handles balanced single-line
quotes, not nested/escaped discourse or arbitrary pragmatic negation; a
quoted-only objective abstains. The inverted conditional scope and morphology
remain lexical. Unknown general semantic competence stays unqualified.

A real 2027 job-market outlook requires dated labour-market evidence, defined
geography/occupations and assumptions, an appropriate modelling method,
multiple scenarios, uncertainty sensitivity and historical out-of-sample
validation. Forecast statements must not be mistaken for future observed
facts. The existing last-value evaluator is a historical baseline, not a
validated labour-market model or authorized forecast service.

### Bayesian, meta and duplicate-time boundaries

- 2,662 finite probability combinations spanning zero, the smallest
  representable positive floats, subnormal/normal boundaries, moderate values
  and near-one probabilities, using an exact Fraction oracle. Baseline
  2,597/2,662 correct (65 false undefined/incorrect posteriors); candidate
  2,662/2,662. Only mathematically positive subnormal-weight cases take exact
  rational arithmetic; normal cases retain ordinary float arithmetic and the
  established four-decimal output. This means no general arbitrary precision
  guarantee. The existing 250 ordinary oracle and 33 type-rejection cases pass.
- Meta engine strategy arrays must be nonempty, identities unique and
  nonblank even for disabled entries, availability boolean if supplied,
  requirements unambiguous typed identifiers and active scores finite.
  Rank by unrounded ratio, round only after selection. Disabled strategies
  retain their prior skip of unused score/requirements fields; omitted
  availability stays the caller-supplied default true, not live availability
  evidence. The 49 existing valid and 25 existing invalid fixtures retain
  their qualified behavior. Reject duplicate claimed availability for one
  identity; do not report a rounded tie as a best-strategy oracle.
- The separate existing metacognitive selector previously selected 3/7
  malformed availability flags. All 7 now reject explicitly; finite
  budget/gain/cost, unique names and requirement/failed evidence checks
  precede selection. 64/64 valid bounded selections retain parity. The
  prior six-fault mutation campaign had a stale contradiction anchor (5/6
  detected); corrected it to the actual predicate and added an invalid
  availability fault. 7/7 introduced faults detected.
- 36/36 duplicate aliases across six offsets, date/year rollover and
  fractional seconds (equal and conflicting values) already failed
  closed; preserved and registered as regression tests. Six malformed
  row/container cases now raise explicit ValueError, not accidental
  destructuring/TypeError. The HTTP endpoint discloses the 500-record bound
  and potential truncation, while preserving its prior read/earthquake/excluded
  counts and no-silent-deduplication policy. Actual isolated HTTP test,
  prior ingest→geo→RAG route and bounded-sample HTTP fixture passed.

### Intelligence routing paths beyond the label classifier

Cross-check the existing tier, direct dispatch, historical capability,
skill and metacognitive paths without introducing another router.

| Path | Valid paired decisions | Reproduced adverse cases and candidate boundary |
| --- | ---: | --- |
| Governed tier | 384/384 identical | 28/28 malformed authorization/capacity inputs previously returned a backend; all 28 now deny |
| Direct tier | 48/48 identical | Combined tier/direct malformed backend set: 10/12 previously returned a backend; all 12 now return no route |
| Capability + runtime intersection | 576/576 identical | Explicit false profile availability previously READY; now UNAVAILABLE. Six malformed flags previously READY; now rejected |
| Provider catalog | Existing strict endpoint/provider gates retained | Three of six malformed enabled flags selected provider; six reject before admission, false remains inactive; duplicate JSON keys rejected |
| Skill | 567/567 same owned agent/task/tier payload except corrected status | Duplicate authority JSON key previously accepted, now rejected by bounded strict parser; status SOURCE_INVENTORY_ONLY replaces misleading QUALIFIED inventory label |
| Metacognitive selection | 64/64 identical | Seven malformed availability fields rejected, as above |

All 1,639 valid paired decisions preserve route/selection results
(with the explicit inventory label correction); no test grants execution
authority. The direct dispatch now also requires exact enabled flags and a
measured fallback to belong to the eligible set. No provider invocation,
spending, activation, host or permission change.

Seven alternating paired process trials before the target-year correction,
3 passes over the 119 objectives per trial (2,499 actual advisory calls per revision). Warm CPU µs
p50/p95: total 102.583/314.252 → 107.919/305.182;
original 84 98.734/283.651 → 107.969/294.993.
Wall p50/p95 102.884/315.392 → 108.101/311.227.
The stricter lexical grammar has a modest median cost; no uniform speedup
claim. For numerical/routing functions, 17 batches of 100 calls per trial:
ordinary Bayes 13.870/25.684 → 13.465/25.633,
extreme Bayes 12.269/26.103 → 25.119/41.429 (previous output could be wrong);
meta engine 14.531/33.261 → 16.057/34.412; metacognitive
0.739/1.471 → 2.430/16.574; tier 1.360/3.045 → 2.122/11.119;
capability 5.778/17.036 → 5.758/18.596; skill 151.032/196.289 →
177.618/264.872; 20-observation forecast 42.343/61.110 →
41.073/70.020. These are isolated source-level resource measurements,
not real model latency, admission throughput, production cost or host
acceptance. Strict validation costs useful work, not grounds to remove it.

The same paired recipe was repeated after replacing 2037 with 2027.
Corrected all-case CPU p50/p95 107.692/909.130 → 109.261/1030.752;
original 84 104.648/735.321 → 109.255/1108.140; wall
107.910/915.939 → 109.397/1032.613. This second trial has much noisier
tails and shows a tail regression, not a universal performance improvement.
The 119/119 corrected routing fixtures, 1,639 paired route decisions and
numeric boundary results remained unchanged. Production latency and actual
workload efficiency remain unqualified.

Remaining: independent multilingual evaluation, real qualified model digests,
actual cross-capability production execution and end-to-end MVP acceptance
through #548, uncertainty calibration on real task evidence. ABEX and DELL
remain parked. No additional architectural layer was created.

## Composed intelligence qualification · 19 December 2026

The existing operational DAG composes four registered responsibilities (research,
data quality, forecasting and verification) into five stages, ending in a
read-back artifact. No new engine, identity, authority or model call is required.
The known objective and strict typed inputs select this bounded workflow; this
is not general semantic routing.

A retrospective 1991–2025 world unemployment series (rounded, supplied from
[Invokely's WDI/ILO table](https://invokely.ai/en/unemployment-rate/world),
dated 8 October 2026) yields a 2027 persistence point estimate of 4.79% and
a descriptive empirical band of 4.34–5.24%. The fixed calibration uses 18
residuals through 2014; 2015 is embargoed and 2016–2025 are ten held-out targets.
The band covers 6/10, below the pre-set 8/10 gate; holdout MAE is 0.496
percentage points (drift comparator 0.529). Execution completed, local rational
arithmetic was reproduced, but historical qualification **failed**. The
estimate is not a qualified forecast or a probability guarantee. Future
accuracy, live World Bank acquisition and external factual verification have
not been established. The fixed World Bank API adapter is tested using wire
fixtures only; it does not silently substitute the supplied snapshot.
Synthetic constant-series passing cases remain provisional.

The owned-work observation exposes current-revision composition receipts,
including failed qualification and absence of external Authority Engine
attestation, in God's Eye. Foreign work remains protected. A recorded source
receipt does not establish current host readiness. Reproduce the bounded
workflow with `python -m unittest discover -s tests -p test_forecast_workflow.py -v`.
Independent evaluation and the actual product acceptance in #548 remain open.
