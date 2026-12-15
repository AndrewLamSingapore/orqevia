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


## Opt-in byte-budgeted cache experiment — 16 December 2026

The default 4096-byte per-result policy is unchanged. The existing class now
has an explicit experimental result_budget_bytes option, bounded by the
original aggregate result-object ceiling (4096 bytes times max_entries).
Eligible individual results are limited to the greater of 4096 bytes and one
quarter of the chosen budget. Least-recently-used eviction enforces both
entry and byte limits. No production caller is enabled.

Paired isolated CPython 3.13.5 x86-64 measurement (seven alternating-order
trials, median microseconds per operation, synthetic JSON, fresh cache):
repeated large 351.302 to 40.421; mixed hot 94.423 to 12.386; mixed scan
91.064 to 95.417; unique large 346.466 to 349.048; repeated small 1.534 to
1.480. At 512 KiB the mixed scan retained 461149 result-object bytes versus
6198 by default, and had 215 versus 704 hits. Retain the default until
representative independent workload qualification establishes benefit.
These are isolated execution measurements, not whole-process RSS, live
runtime savings, energy measurements, or independent acceptance.
