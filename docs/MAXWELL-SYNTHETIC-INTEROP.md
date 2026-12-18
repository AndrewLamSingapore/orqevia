# ORQEVIA–Maxwell synthetic evidence interoperability

First bounded **source-level** integration demonstration. ORQEVIA hosts a standalone harness, not a live runtime dispatch or agent-authorization system. The scope is fixed to the public Maxwell educational estimator at commit `50a07f7d538092b3af882f88ac42c870de801756`, clean checkout required. It executes a single synthetic workload (700 cartons, one SKU, five workers, no special handling) and retains only worker-hour estimates, not pricing or customer data.

Python creates a versioned, domain-separated receipt containing the exact source revision, scope, classification and SHA-256 of canonical ASCII JSON array bytes. An ephemeral Ed25519 private key signs the fields and is never serialized. Node independently verifies the bytes, pinned scope, result and signature with a separately supplied demo public key, plus negative cases. The key is generated in the same isolated run: it is **not** external identity verification, trusted production signing authority, or proof of real-world authorization.

[Workflow history](https://github.com/AndrewLamSingapore/orqevia/actions/workflows/maxwell-synthetic-interop.yml). Run artifacts contain the synthetic artifact, receipt, public key and report only. Retention: 14 days. Verify each dated run before asserting success.

Next gates: reviewed runtime dispatch adapter, separate trust-root provisioning, revocation and replay policy, independent authorization evidence, and a separately tested public browser import. The existing Authority Engine fixed synthetic receipt is a different demo schema/key and does not yet verify this new receipt. No live systems, wallets, network actions, customer information, or financial authority are involved.

## Results as a Service — first qualification candidate (17 December 2026)

The proposed outcome is a reviewable **container workload planning brief**, not
a quote, crew assignment, guaranteed completion time or measured cost saving.
Reuse Maxwell's owning deterministic estimator and ORQEVIA's evidence SDK; do
not create another estimator or production dispatch authority.

### Established baseline

[Python domain qualification PR #630](https://github.com/AndrewLamSingapore/orqevia/pull/630)
passed the [cognitive fabric qualification workflow](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48563474099).
The existing [pinned Maxwell qualification](../scripts/qualify_maxwell_cognitive_adapter.py)
compares four synthetic workload cases against independently implemented exact
rational arithmetic. It records a disposable receipt and ledger check. This
is source/test evidence only; its unsigned receipt has PARTIAL verification.
The pinned estimator revision is `e096aef5232240dc96f6da90c7ae2557fc1c439e`.
It does not authorize execution in a private runtime. The independent MCP
mission qualification [run 50049406100](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50049406100)
demonstrates governed deterministic execution separately, not an end-to-end
Maxwell MCP workflow.

### Proposed outcome contract and release gates

| Gate | Required evidence | Current disposition |
| --- | --- | --- |
| Objective | Explicit operation, container size, carton count, SKU count, crew options, handling assumptions, requested time window | Synthetic inputs supported; operational scope requires review |
| Calculation | Exact parity with owning pinned estimator; reviewed input bounds; independent arithmetic; no price or customer records in public artifacts | Four synthetic parity cases qualified at the dated revision |
| Governance | Approved read-only local tool, explicit scope, caller identity, bounded request, stable task/idempotency key, denial before dispatch | Maxwell-specific MCP dispatch not qualified |
| Delivery | Inspectable planning brief with assumptions, candidate crew options, elapsed and worker-hour estimates, source revision and limitations | End-to-end delivery not qualified |
| Verification | Independent recalculation; artifact digest; replay and tamper rejection; missing evidence produces abstention; no unverified success promotion | Separate receipt and MCP proofs exist; integrated gate outstanding |
| Real operational value | Human-approved anonymised job observations, predeclared holdout, baseline comparison, decision usefulness and uncertainty | No measured outcome |
| Acceptance | Named authorised reviewer approves result against agreed criteria; rejected or incomplete results are not accepted outcomes | No commercial acceptance |

### Evaluation method

Freeze the baseline estimator and a comparison protocol before examining
holdout jobs. Obtain explicit authority for access to anonymised operational
records; keep customer identities, rates, raw records and credentials out of
public evidence. Record crew size, actual worker-hours, elapsed hours, handling
and site conditions, and the reason for any exclusion. Evaluate absolute
worker-hour error, signed bias and elapsed-time error on identical holdouts;
report sample counts, exclusions, uncertainty and cases where the system
abstains. Compare preparation time using equivalent tasks and consistent timing
rules. Record reviewer acceptance separately from prediction accuracy.
Set minimum sample size and tolerances with the operational reviewer before
testing; there is no evidence-based numerical threshold yet. Do not imply
savings, safety, operational readiness or revenue from synthetic tests.

### Integrated implementation gate — passed in isolation

Compose a restricted MCP-to-Maxwell fixture using the existing canonical
mission interface, exact reviewed estimator bytes and disposable evidence
storage. Independently verify the result and artifact digest and require
same-task replay, modified-request denial, foreign-access denial and revoked
authority denial. Keep customer data, actual commercial rates, external
requests, private runtimes and crew dispatch out of scope. Publish the dated
test evidence only after the exact candidate passes CI. A real pilot requires
a separate authorized agreement and measurement plan.

### Integrated qualification — passed 17 December 2026

The opt-in `qualify_mcp_mission.py --maxwell-probe SDK_PYTHON PINNED_CHECKOUT`
uses actual MCP stdio, a disposable scope-bound backend and the existing pinned
four-case Maxwell parity qualification. The tool accepts only two fixed case
identifiers; its backend computes the qualification once after scope checks
and submits a selected planning brief plus its unsigned receipt through the
canonical JSON-format mission and artifact interface. It does not add a new
production deterministic operation or MCP route. The observed synthetic first
case is 800 cartons, 20 SKUs, four workers, special handling: 17.75 estimated
worker-hours, 4.5 planned hours per worker, 18 billable worker-hours. These are
teaching assumptions, not measured productivity or an actual quote.

The test independently recalculated and bound the selected result to its
receipt, verified artifact integrity, denied tampering, modified replay, invalid
input, cross-client reads and revoked replay, and preserved one task on SDK
subprocess restart. The in-memory qualification cache and synthetic principal
are fixture-only; backend process restart, arbitrary workload inputs, live
Maxwell runtime dispatch, production signing, real customer value and RaaS
commercial acceptance remain unqualified. The SHA-256 probe remains separately
required. The exact reviewed head `8944920d571ce04be433b5f1915bf12a44c6d607` passed all four pre-merge workflows and was merged in [PR #987](https://github.com/AndrewLamSingapore/orqevia/pull/987) at `82d11035678451474ea4d13c781537ec3f0da9e2`. [Observed isolated MCP run 50080154989](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50080154989) emitted `ISOLATED_MCP_MAXWELL_PLANNING_BRIEF`, protocol 2025-11-25, one mission, one fixture computation, zero model calls, VALID receipt integrity, PARTIAL_UNSIGNED receipt verification, production=false and commercial_acceptance=false. These are controlled synthetic results, not measured customer value. Post-merge workflows are separate evidence.


## Variable workload qualification — passed 17 December 2026

The isolated probe accepts a strictly parsed JSON object containing only
operation, container size, cartons (1–100,000), SKUs (1–1,000 and no more than
cartons), special-handling boolean, maximum crew (1–16), and target time in
half-hours (1–336). These are test resource bounds, not business capacity limits.
No free-form customer data, prices, endpoints or dispatch authority are accepted.
Each crew scenario uses the pinned owning estimator and exact rational parity.
Among candidates meeting the illustrative rounded duration target, choose the
lowest billable worker-hours, breaking ties by smaller crew. If none qualifies,
return no recommendation. Actual site feasibility is not established.

The passing probe tested two distinct missions, one feasible and one deliberately
infeasible, checks all crew rows and the selected result against the oracle,
binds job context and workload evidence to the receipt, verifies artifact
digests, denies receipt tampering, malformed inputs, duplicate fields, wrong
types, out-of-bounds requests, cross-client access and revoked authority.
Canonical JSON reordering on MCP subprocess restart recovered the original
task; modified replay and excess fixture requests were denied. The fixture
permits at most two distinct keys, and uses only an in-memory per-key cache.
This is not durable backend restart recovery or a production MCP adapter.

[Run 50085389494](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50085389494) emitted `ISOLATED_MCP_MAXWELL_VARIABLE_PLAN`: 735 cartons, 14 SKUs, special handling, eight crew options, four-hour target, four workers selected, 15.581 estimated worker-hours and 16 billable worker-hours. A second infeasible case returned no recommendation. Eight malformed or excessive inputs were rejected, the two-key budget was enforced, two missions and two fixture computations were recorded, and zero model calls occurred. Receipt integrity was VALID, verification PARTIAL_UNSIGNED, production and commercial acceptance false. All six pre-merge workflows passed at `f743c8c9434ac7b25792a872344726e0879974de`; [PR #989](https://github.com/AndrewLamSingapore/orqevia/pull/989) merged at `bf2f9b9cf335a4fa584f6b73caa58048380df5a8`. The result establishes bounded synthetic parity, not general accuracy or operational feasibility. Signed independent trust, actual productivity, operational
approval and commercial RaaS acceptance remain separate gates.

## Canonical backend and signed artifact recovery — 18 December 2026

The variable workload qualification above describes the original fixture scope.
Subsequent [PR #997](https://github.com/AndrewLamSingapore/orqevia/pull/997)
merged at `63bc84829edae2b665d03de14d9fa1065296fac7` after four successful
exact-head workflows, including [isolated MCP qualification](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50148194771).
[PR #999](https://github.com/AndrewLamSingapore/orqevia/pull/999) then merged at
`efde520188ab79d91d62c5a0e4e10674d8562299` with four successful exact-head
workflows and [isolated MCP qualification](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50151066469).
The three observed post-merge push workflows also succeeded, including
[canonical CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50152080019).

The existing probe now reopens disposable canonical storage in a fresh
Python process. It checks completed task and artifact identity, original
artifact bytes and digest, canonical same-key replay, changed-request conflict,
foreign-client denial, revoked authorization and durable mission counts.
A parent test oracle signs the delivered artifact with a disposable Ed25519 key,
binding task/artifact identity, request digest and pinned estimator revision.
The new backend verifies the original signature with separately supplied fixture
public material and rejects altered bytes, missing trust pins, revoked grants
and expiry. No production signer or external trust authority is established.

**Qualified only in isolation:** canonical fresh-process retrieval/replay and
original signed artifact verification. Full MCP bridge/cache recovery,
production key custody, authorized operational dispatch, actual hosted runtime,
site feasibility and independent customer acceptance remain unqualified. The
existing [#981](https://github.com/AndrewLamSingapore/orqevia/issues/981),
[#557](https://github.com/AndrewLamSingapore/orqevia/issues/557) and
[#643](https://github.com/AndrewLamSingapore/orqevia/issues/643) gates remain
open for those scopes. Do not repeat merged fixture work or promote synthetic
evidence to operational or commercial acceptance.
