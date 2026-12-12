# GENESIS — Civilian intelligence architecture / 综合创世纪架构

Status: proposed architecture doctrine, 10 December 2026. Not a runtime release, certification, affiliation or production-readiness claim.

## Purpose and scope

GENESIS is an architectural framework, not another agent, service, management hierarchy or replacement identity. ORQEVIA remains the sole active intelligence system and the governed coordination core. VELYQUA and THE PORTAL remain sovereign biological and scientific domains; Authority Engine may provide a separately qualified public evidence and accountability interface. The six external inspirations are conceptual analogies only: no partnership, access, endorsement or technical replication is asserted.

## Identity separation and existing interfaces

The civilian architecture is distinct from the existing [Genesis–ORQEVIA synthetic experiment](GENESIS-SYNTHETIC-INTEROP.md) tied to sky-tablet. Do not repurpose its namespace, workflow or scientific claims. Reuse the existing domain-owned VELYQUA observation contract (`app/observation_integration.py`) and existing cognitive, evidence and recovery interfaces. The isolated civilian observation fixture is a strict synthetic-only candidate, not a replacement for domain ingress. It rejects unsupported fields, identities, units, nonnumeric values, stale/future/inverted timestamps and inconsistent digests. It cannot authenticate provenance, detect replay across invocations, accept measured observations, predict outcomes or authorize action. The 15-minute freshness limit and broad numeric bounds are fixture assumptions only, not biological care thresholds.

## Existing baseline

Read [current source state](../ORQEVIA-CURRENT-STATE.md), [unified operational architecture](TOTAL-INTEGRATION-ARCHITECTURE.md), [independent AI profile](INDEPENDENT-AI-PROFILE.md), and [verifiable agentic intelligence](VERIFIABLE-AGENTIC-INTELLIGENCE.md). PR [#639](https://github.com/AndrewLamSingapore/orqevia/pull/639) consolidated specialist evidence, hypothesis binding and evaluator scope corrections (merged; four PR-head workflows successful when inspected). This does not certify deployment, substantive reasoning competence or physical control. Maintain 21 capability identities and 29 owned responsibilities; direct dispatch remains the default.

## Six pillars

| Pillar | Candidate capability | Qualification gate |
| --- | --- | --- |
| Systems architecture / 体系架构 | Versioned task and evidence interfaces; reuse existing coordinator | Contract conformance, authority denial and backward compatibility |
| Collective intelligence / 协同智能 | Bounded specialist contributions and explicit disagreement | Missing/duplicate/contradictory contributions, correlated failure and independent evaluation |
| Predictive simulation / 预测模拟 | Advisory scenario comparison, uncertainty and domain-owned digital twins | Time-separated validation, simple baseline comparison, error and calibration reporting; no unsupported forecasts |
| Environmental sensing / 环境感知 | Read-only domain observations and timestamped quality metadata | Missing, stale, replayed, miscalibrated and out-of-order inputs rejected or labelled |
| Modular resilience / 模块化韧性 | Fault isolation, recoverable tasks and bounded retries | Failure injection, backup restoration, rollback, resource limits; measured RTO/RPO before claims |
| Machine perception / 机器感知 | Optional multimodal observation adapters | Labelled datasets, uncertainty/abstention, distribution shift and sensor conflict testing |

## Authority and data flow

Observe → interpret → predict (optional) → verify → decide → authorized action (optional) → measure → propose improvement. Every stage has a terminal failure or abstention path. No observation, model output, consensus, score or external document grants authority. Verification separates deterministic checks, model judgment and independent domain evidence. A simulated result is not an observed fact. Never silently truncate evaluator scope. No self-modification, unapproved retraining or autonomous change to execution policy.

Reuse existing authentication, local-only precedence, reviewed model policy, credential isolation, spending caps, evidence receipts, durable task state and authorized execution interfaces. No new external network, model, host, wallet, sensor actuator, production or financial authority. Domain adapters are deny-by-default and read-only initially. No raw private domain data moves across boundaries by default. Signed receipts and public anchoring require separate qualification; never expose secrets or private evidence.

## Candidate contract (design; isolated observation and prediction fixtures)

A versioned observation envelope carries domain and schema identity, opaque observation ID, observed and ingested timestamps, units, source reference and content hash, quality flags, classification and permitted scope. A separate prediction envelope references the input snapshot, model/algorithm version, horizon, assumptions, uncertainty and validation evidence. A decision record binds the objective, full evaluated scope, evidence references, conflicts, verification status, policy decision and terminal outcome. IDs and hashes support integrity, not truth or authorization. Authenticate provenance at ingress; reject unknown schemas, expired scope, unsupported units and missing mandatory fields. Keep data minimization, retention and redaction domain-owned. Specify size/time budgets and fail closed when exceeded. No action endpoint in the initial candidate.

## Offline predictive comparison candidate

Reuse `app/predictive_intelligence.py` persistence baseline in `scripts/civilian_predictive_benchmark.py`. Four explicitly invented, equally spaced temperature families (constant, linear, reversal, oscillation) each have six training values and four chronological one-step held-out targets. Compare a fixed two-point trend against persistence, report MAE in integer centidegrees, per-case input-prefix SHA-256 and dataset identity, and retain every family. The trend interval radius is the maximum absolute training residual; report held-out empirical coverage, not calibrated probability. Predictions may use previously observed held-out values but never the current or later target. No model selection, real sensor data, physical model, safety threshold, scientific validation or action authority. These hand-designed cases are not independent evidence of forecasting competence. The isolated fixture does not authenticate provenance or implement the full prediction/decision contract. Run `python -m scripts.civilian_predictive_benchmark` and `python -m pytest -q tests/test_civilian_predictive_benchmark.py` in a disposable checkout.

## Synthetic predictive decision contract

`python -m scripts.civilian_predictive_decision` recomputes the complete fixed benchmark before producing a versioned decision receipt. It rejects altered nested values, missing families, extra fields, duplicate JSON keys, nonfinite values and over-budget inputs. The receipt binds the dataset, benchmark and decision fingerprints; it reports per-family candidate performance and coverage without suppressing failed cases. This is same-source reproducibility, not independently authenticated evidence. Every accepted report withholds operational recommendations and grants no action authority. No live model selection, persistent learning, calibration, measured observations or physical control. Invalid evidence raises a validation error and produces no receipt.

## Synthetic institutional learning candidate

`scripts/civilian_institutional_learning.py` accepts only the previous complete recomputed benchmark. It retains per-family wins, losses and ties, flags recurring losses, and freezes a family-labelled selection of trend or persistence before evaluating distinct source-visible synthetic series. Academy training and assessment use existing separate scenario interfaces; no certification is granted. The candidate receipt binds the previous decision, frozen policy, all evaluation cases, and error totals. The existing governed knowledge store retains the receipt as owner-private INFERENCE; replay is idempotent, retrieval checks scope, provenance, integrity and full recomputation. A third fixture set evaluates the reloaded policy without updating it. No separate store or Academy is created. This is an offline adapter using an explicitly supplied authenticated context, not a deployed authentication endpoint. Existing Library skill publication is not invoked: it remains separately governed and requires appropriate domain-specific acceptance and owner authorization. No live learning, model retraining, self-modification, calibration, independently blind evaluation, or action authority. Family labels are supplied and fixtures share designed patterns; improvement does not establish generalization to new domains. Run `python -m pytest -q tests/test_civilian_institutional_learning.py` in an isolated checkout.

## Synthetic metacognitive audit candidate

`scripts/civilian_metacognitive_audit.py` reuses the existing metacognition primitives for belief contradiction, competing hypotheses and scoring. A separate integer arithmetic implementation cross-checks the cycle-five forecast policy and aggregate errors against shared source-visible fixtures; it is not independent provenance or a complete receipt verifier. A fourth deliberately shifted synthetic fixture set challenges the frozen policy. The audit retains favorable and unfavorable evidence, reports family regressions, Brier score and five-bin ECE for training-derived trend-win frequencies, and recommends candidate quarantine on any family regression. Scores are fixture diagnostics only, not live calibration. Persistence is a comparison fallback, not authorized execution. No active policy changes, rollback execution, native Library publication, model training or deployment. A future externally controlled held-out suite and authenticated Library admission remain mandatory. Run `python -m pytest -q tests/test_civilian_metacognitive_audit.py`.

## Delivery order and gates

1. Preserve and qualify current cognitive baseline; independently verify role competence, contradiction adjudication and current host deployment. Do not treat a merged PR as runtime evidence.
2. Review this doctrine; map existing code and contracts before adding any implementation. One consolidated candidate branch/PR per batch. No parallel coordinator or duplicated evidence store.
3. Specify observation/prediction contract and deterministic validation in an isolated, standard-library offline fixture lab; adversarial regression and canonical CI registration required. No production interface change.
4. Run a read-only VELYQUA pilot with synthetic then separately authorized measured observations. Compare against a simple persistence baseline using held-out time windows; report errors, calibration, sample limitations and abstention. No autonomous life-support control.
5. Qualify THE PORTAL's research evidence and hypothesis interfaces using reproducible source-bound experiments. Distinguish hypothesis, simulation and verified discovery.
6. Qualify resilience, independent security review, domain interoperability and actual host deployment with explicit authorization and rollback. Public claims remain limited to observed evidence.

## Acceptance register

| Gate | Required evidence | Status |
| --- | --- | --- |
| G0 source baseline | Merged revision, required CI, reconciliation | Partial: PR #639 PR-head CI verified; current deployed state unverified |
| G1 doctrine | Review of boundaries, domain ownership and implementation plan | Proposed |
| G2 contract | Versioned schema, invalid-input tests, no-authority regression, canonical CI | Partial candidate: synthetic observation, prediction and decision fixtures; full contracts and CI pending |
| G3 cognitive competence | Held-out tasks, contradiction adjudication and independent verifier | Unverified |
| G4 predictive pilot | Predeclared metrics and baseline, held-out measured data, uncertainty | Synthetic comparison candidate; measured pilot and calibration unverified |
| G5 resilience | Failure injection, recovery receipts, measured resource limits | Unverified |
| G6 integration | Domain consent, scoped interfaces, provenance, isolation and security tests | Not implemented |
| G7 deployment | Exact runtime revision, observed health, rollback and independent acceptance | Unverified |

Record PASS, FAIL, BLOCKED or NOT APPLICABLE per applicable test with revision and evidence references; untested is never PASS. Keep design, source implementation, fixture tests, live tests, deployment and operational qualification separate. No numerical readiness percentage without a defined denominator and observed test results.

## Non-goals

No replication of military or space systems, no national-scale infrastructure requirement, no new hardware assumptions, no identity revival, no automatic deployment, no cross-domain credential sharing and no claims of scientific discovery from generated text alone.


## P5 integrated acceptance checkpoint — 11 December 2026

Owner priority: P5 first. Use the existing G0–G7 requirements to drive the remaining work, not to waive dependent evidence. This is a dated internal readiness review, not an L7 certificate, a replacement authority, or reactivation of the parked legacy Azure assessment programme. GENESIS remains an architecture of ORQEVIA; the historical per-capability L7 projection in `app/agent_certification.py` remains distinct. No agent level is assigned here, no signed record is generated, and no external certification claim is made.

Inspected canonical source: `8bd96948d3a01b4d6a394af4f8035f8973158aa2`. [GENESIS PR #653](https://github.com/AndrewLamSingapore/orqevia/pull/653) and [status PR #658](https://github.com/AndrewLamSingapore/orqevia/pull/658) merged. [Latest canonical CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48760276011) passed with 6,732 tests, 221 subtests, 2 skipped and 1 warning. This supersedes earlier source-candidate CI observations only. The original acceptance register above is preserved as design history.

| Gate | Current disposition | Evidence and remaining acceptance |
| --- | --- | --- |
| G0 source baseline | PASS (source only) | Merged source, exact-revision canonical CI; deployed identity belongs to G7. |
| G1 doctrine | PARTIAL | Doctrine merged; independent boundary/domain-owner acceptance not evidenced. |
| G2 contract | PARTIAL | Isolated observation, prediction, decision and learning fixtures passed canonical CI; full authenticated ingress, provenance and integration not qualified. |
| G3 cognition | NOT RUN (independent live evaluation) | Historical semantic receipt 14/16 correct, 13/15 confident correct, two false confident contradictions; no new live model or blind custody. Execute existing semantic protocol with frozen labels and independent evaluator. |
| G4 prediction | PARTIAL | Historical atmospheric CO2 evaluation: 626 final-test targets, persistence MAE 0.416134 ppm; trend 0.542332 ppm; seasonal 1.507827 ppm. Persistence coverage 557/626; not aquatic validation or operational calibration. Require separately controlled measured domain data. |
| G5 resilience | PARTIAL | [Earlier dual-architecture runtime qualification](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48720555365) on pre-GENESIS source 04edd64: 60/60 deterministic cases per architecture, no model calls; restoration and least-privilege steps succeeded. Repeat for actual candidate runtime and measure recovery/resource budgets. |
| G6 integration | PARTIAL | Existing cross-product synthetic evidence tracked in [#557](https://github.com/AndrewLamSingapore/orqevia/issues/557); actual authorized GENESIS domain interoperability, authenticated provenance and independent isolation acceptance remain unverified. |
| G7 deployment | NOT RUN (current live acceptance) | No authenticated ABEX/DELL source/image/health receipt or independent acceptance available in this review. Obtain scoped host evidence and demonstrate rollback. |

Certification disposition: WITHHELD. A passed source gate is not a passed system gate; partial evidence is not an award. Existing [#617](https://github.com/AndrewLamSingapore/orqevia/issues/617) owns host discovery and bounded local intelligence; [#557](https://github.com/AndrewLamSingapore/orqevia/issues/557) owns interoperability; [#643](https://github.com/AndrewLamSingapore/orqevia/issues/643) owns integrated commercial maturity. Reuse their acceptance procedures, existing Academy/Library admission and the GENESIS semantic qualification protocol. For P5, obtain authenticated runtime and independently controlled challenge evidence first, retain counterevidence and abstentions, then qualify durable learning, autonomous product delivery, security, recovery and sustained operation as applicable. Record exact scope, revision, dates, evidence custody, independent reviewer and residual limitations before any promotion. No private host or customer evidence in public source, new credentials, cloud provisioning, live spending, production mutation, authority extension, or revival of retired identities is implied.
