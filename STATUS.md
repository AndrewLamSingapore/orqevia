# ORQEVIA status pointers

Read [the current source state](ORQEVIA-CURRENT-STATE.md) and
[the consolidated sweep](docs/ESTATE-SWEEP-20261106.md).
Source checks are not runtime verification.

The host checkpoint and actual acceptance receipts establish deployed versions,
service health, admission state and tested outcomes. A requirement, source edit,
historical manifest, model answer or CI result cannot establish those facts.

Each product owns its source, configuration, contracts, and domain records in its repository.
Preserve authentication, user isolation, secrets, HTTPS, user data, models and
rollback evidence. The wallet audit remains read-only; REA and MiroFish remain excluded.

Earlier portfolio status text is retained byte-for-byte in
`docs/history/status-authority-retirement-20261106/STATUS.md.txt`.
It is dated evidence, not current architecture or a pause instruction.

## Public profile maintenance · 26 November 2026

The public README now follows the current source-state pointer and links the VELYQUA product website and current Portal experience. This is documentation maintenance; private runtime identity and acceptance were not reverified.

## Symbolic search maturity candidate · 10 December 2026

Candidate branch `maturity/bounded-symbolic-search-20261210` from `51003e0bcd961e7cfbe2892185ad8ff37e1661b1` adds monotone partial-assignment pruning and visited-node receipts to the existing bounded constraint engine. The added finite-domain exhaustive oracle covers 2,000 synthetic problem combinations plus resource-budget regressions. This is source-only work pending CI, merge and ABEX acceptance. No neural-model benchmark, external validation, or deployment claim is made. Existing authorization and search ceilings are unchanged.

The same candidate now includes an opt-in `AdaptiveInferenceRouter.solve_constraints` route using the existing local gateway for one untrusted witness proposal, deterministic integer witness checking, and bounded symbolic fallback. Model abstention/failure cannot prove UNSAT; search exhaustion stays UNKNOWN. `scripts/evaluate_hybrid_constraints.py` provides paired symbolic-only, neural-only, and hybrid evaluation of 27 synthetic fixtures; absent a gateway, model-dependent results are null. New fixture tests cover permission denial, duplicate JSON keys, invalid witnesses, gateway failures and paired ablation. Actual model and ABEX runtime qualification remain outstanding; no production promotion is asserted.

## GENESIS canonical source integration · 11 December 2026

[PR #653](https://github.com/AndrewLamSingapore/orqevia/pull/653) merged at `10789bf2be39aaa3de73cc6fa176b09ae38087bb`. Nine PR checks passed; [canonical post-merge CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48723283169) reported 6,732 passed, 2 skipped, 1 warning and 221 subtests passed. Product source integrity and mirror sync succeeded. This closes source integration only. Actual ABEX/DELL runtime identity, independent semantic evaluation, Academy/Library admission, independent product delivery, commercial operation and L7 acceptance remain unverified. Follow the existing [host audit](docs/audits/2026-12-07/HOST-CLI-MCP-AUDIT.md) and [semantic qualification protocol](docs/GENESIS-SEMANTIC-QUALIFICATION-20261211.md). No deployment or execution-authority change is implied.

## CLI and MCP qualification candidate · 10 December 2026

See [the staged qualification contract](docs/audits/2026-12-10/CLI-MCP-QUALIFICATION.md). This branch contains bounded source changes and synthetic regression cases; current physical-host inventory, external MCP interoperability, deployment and agent qualification remain unverified. No owner Verified status is changed.


## Source minimization and integrity qualification · 13 December 2026

Canonical source checkpoint [`11920368331c`](https://github.com/AndrewLamSingapore/orqevia/commit/11920368331c6e5011071426bca73c1b99d16e74): [#822](https://github.com/AndrewLamSingapore/orqevia/pull/822) excludes historical evidence from the Docker context; [#823](https://github.com/AndrewLamSingapore/orqevia/pull/823) removes four retired orchestration functions (126 lines); [#824](https://github.com/AndrewLamSingapore/orqevia/pull/824) deletes a byte-identical retired logo (1,531,581 tracked bytes); [#825](https://github.com/AndrewLamSingapore/orqevia/pull/825) removes unused specialist metadata, stabilizes explanations and excludes 31 development-only files from the runtime export (211,084 tracked bytes estimated). Source and regression checks passed; no deployed storage saving is asserted.

At the same canonical base, [#766](https://github.com/AndrewLamSingapore/orqevia/pull/766) (`ef8f81b46f714df273da31e050283c61512acd96`), [#767](https://github.com/AndrewLamSingapore/orqevia/pull/767) (`2aa5877854f39633afd7b9ad9c2028f9faa0a961`) and [#821](https://github.com/AndrewLamSingapore/orqevia/pull/821) (`be8bf72e8100ba16344749ac3579b1def69212a7`) passed 10/10, 6/6 and 9/9 observed workflows respectively. These are unmerged candidates; independent consequential review remains outstanding. #826 is superseded by #825; #801 and #792 are superseded as separate integration routes by #821. Original source and history remain available.

ABEX/DELL deployed revision, runtime acceptance, historical data reconciliation and production activation remain unverified. Respect the physical-host hold in #742; no owner Verified classification, paid execution, live mutation or deployment is implied.

## Portable cloud runtime remediation candidate · 13 December 2026

The candidate branch changes optional media defaults to portable inert inputs, adds a cloud-only startup overlay and extends the existing SQLite backup inventory and scratch restore checks. See [candidate contract](docs/CLOUD-RUNTIME-CANDIDATE.md). Shared-state ownership, live inference, TLS, off-host recovery and independent production acceptance remain unverified. No live host, production admission, provider account or credential was changed.


## Authority and retry integrity candidate · 16 December 2026

The existing isolated Phase 2 kernel candidate tightens authority clock/expiry
validation and serializes retry accounting with the active-objective check.
Regression cases cover malformed expiry/clock values, concurrent equivalent
attempts and a pause before retry recording. Candidate source only; fresh CI,
independent review and production integration remain unverified.

The canonical runtime qualification remains tracked by PR #851. Do not infer
production autonomy, isolation or independent task success from candidate tests.
Measure task outcomes against external acceptance criteria, denial of unauthorized
actions, restart/replay recovery, handoff overhead, latency and cost per accepted
outcome. Preserve the existing release and host boundaries; no additional
coordinator, provider activation or live deployment is implied.

## Scaffolding source simplification · 19 December 2026

[PR #1051](https://github.com/AndrewLamSingapore/orqevia/pull/1051) removed the forwarding scaffolding facade; canonical `5e3710f4cc4fd3395e15e8e6e3c4705cb8316402` passed all five observed post-merge workflows, including [ORQEVIA v1 CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50354162259). The next source candidate removes the unreferenced static `plan_repair` helper and its dedicated test, not the independent repair implementations. Local Python AST parity, nine-generator byte/fingerprint parity and materialization/overwrite checks passed. Repository CI remains required for the candidate; external Python importers and physical-host acceptance are not established. No deployment, financial, provider or execution-authority change is implied.

## Strategic mission alignment · 19 December 2026

The Owner directed that ORQEVIA's greater vision and principles guide ongoing
engineering and parked physical ABEX/DELL verification. The existing strategic
mission is the single decision reference for outcome-first delivery, atomic
intelligence, elimination of proven redundancy, accessible UX, actual
interoperability, evidence and controlled learning. AGENTS.md and the shared
channel contract point to it, including the bounded ORQEVIA MVP outcome and
its existing G0–G6 acceptance questions; the change introduces no runtime mechanism,
new approval or production claim. Continue reversible source and isolated
off-host qualification; physical-host, deployment and independent acceptance
remain outstanding. The runtime replacement remains a draft (#851) and the
legacy OS advisory record (#589) is not closed by documentation or CI.

## Visible, simpler public interface · 19 December 2026

The public surface removes uninformative labels, ornamental numbering, redundant
calls to action, the mobile menu toggle and superseded styling. All six public
navigation destinations are exposed directly at every viewport; capability text,
the workflow sequence, verification disclosures, branding, and authorization
boundaries are retained. Local FastAPI route checks and exact feature/content
parity passed; [PR #1054](https://github.com/AndrewLamSingapore/orqevia/pull/1054)
merged at `e0f168741df1e8727547e4a16fadf493dae939be` after all five observed PR
workflows succeeded. Actual public visual and physical-device acceptance remain
outstanding; no runtime deployment change is implied.

## Directly visible authenticated evidence · 19 December 2026

The Command Center candidate replaces all 14 static disclosure widgets and
nine dynamic disclosure construction sites in seven modules with directly
readable sections. Returned geospatial records are displayed in full within the
existing 200/500-record server bounds; no additional retrieval or authority is
granted. Generated files, schemas, source passages, diagnostics, and forms retain
their original content and identities. Separate workspaces, conditional
operation inputs, account isolation, credentials, API permission checks and
explicit archive retrieval remain unchanged. The existing shell cache advances
coherently to v59. Local checks: 183 Node regression cases passed, including a
500-record exact payload oracle and identity-transition denial; static markup
parity preserved 238 element identities, 169 form/control/link/script entries,
and all protected/state-dependent hidden attributes. [PR #1055](https://github.com/AndrewLamSingapore/orqevia/pull/1055)
merged at `da17506c4a32db091255c3a1afb966ee07f86486`; all five observed PR and
post-merge workflows passed, including cross-browser fixture assurance. Actual
physical-device and deployed acceptance remain outstanding; ABEX and DELL are parked.

## Atomic capability evidence qualification candidate · 19 December 2026

The existing read-only local capability assessment treated a malformed string
as a list of verified capabilities, silently accepted duplicate JSON keys that
could erase failure evidence, and accepted truthy non-boolean availability or
string-valued capability sets. All three false-ready cases were reproduced
off-host. The candidate reuses the existing bounded strict JSON atom, enforces
typed capability evidence, rejects contradictory/duplicate entries, and excludes
malformed in-memory candidates without granting new execution authority.
An isolated exact-source comparison preserved 432 valid route decisions and
rejected 52 malformed evidence/metadata cases. Warm synthetic assessment CPU
medians were 1.985 versus 4.608 microseconds per route (10 alternating 10,000-call
trials); correctness costs approximately 2.6 microseconds here, not a measured
live inference speedup. [PR #1056](https://github.com/AndrewLamSingapore/orqevia/pull/1056)
merged at `d2f4d3da7cc450e4ca39550c1499b5e9c7b59d32`; all five observed PR and
post-merge workflows passed. No model, process,
agent, provider activation, firmware, credentials, physical host or deployment
changed. See the existing [atomic qualification register](docs/ATOMIC-INTELLIGENCE-QUALIFICATION.md).

## MVP terminal evidence candidate · 19 December 2026

The existing #548 inventory handoff now has a source-level integration regression
candidate joining authenticated local-only zero-cost dispatch to the existing
worker, strict response parser, durable terminal receipts and the same fixed
inventory compiler. Source-level isolated checks previously exercised the actual
SQLite queue and mock HTTP transport, preserving rejected duplicate-key output,
one attempt with no terminal replay, and request provenance; the disposable CLI
oracle detected an injected stock-threshold equality fault and a fresh-directory
repair restored the expected result without changing stored data. The joined
regression additionally checks request and schema hashes, denied unauthenticated
reads, and the original candidate's bytes. [PR #1057](https://github.com/AndrewLamSingapore/orqevia/pull/1057)
merged at `e1201fe8cdbcda399d71b415916bec7818a83f41`; all four observed PR
workflows succeeded. Post-merge ORQEVIA v1 CI, CodeQL and source integrity
passed; the mirror workflow failed Gitee authentication and skipped AtomGit
(run 50419921285). Mirror parity is not established. No new runtime path, role, provider, deployment, paid
inference or independent live-agent certification is implied. ABEX/DELL remain
parked; #548 and its actual MVP acceptance gates remain open.

## Maximum-lean atomic qualification candidate · 19 December 2026

Owner requested each atom be qualified for correctness, reliability, resource
efficiency and explicit unsupported-input behavior. The existing
[atomic qualification register](docs/ATOMIC-INTELLIGENCE-QUALIFICATION.md)
records a measured source-level sweep: 1,286 valid JSON operation/input pairs,
105 rejection comparisons, 130 digest inputs, 15 flat-schema cases, seven
retrieval checks, 128 weighted cases, 15 forecast-evaluation cases and all
12 advisory engines (269 expected-result cases and 12 missing-input rejections).
The candidate removes repeated UTF-8 size validation within the already-bounded
exact-operation path (large-text traced allocation peak about 16.5% lower in
scratch), rejects malformed semantic taxonomies before gateway submission, and
rejects ambiguous duplicate-key semantic proposals. Valid semantic stub request
and result parity 67/67, malformed taxonomy denial 14/14 and malformed output or
transport abstention 16/16. Existing lexical diagnostic only 4/24 exact matches;
no general semantic competence claimed. Bayesian boolean priors, meta truthy
availability and duplicate prediction timestamps remain recorded limitations,
not qualified failure boundaries. Initial #1058 canonical CI (run 50420800459)
reported 7,530 passes, 522 passing subtests and two failures in the pre-existing
native exact-operation instrumentation: it counted calls to the public parser
rather than the shared decoder. The follow-up preserves the original single
parse/no-cache/no-digest/no-model assertion, additionally checks bounds before
decoding and oversized-input denial. Fresh canonical CI is required.
No model, provider, host, deployment, permission or execution authority changed.

[PR #1058](https://github.com/AndrewLamSingapore/orqevia/pull/1058) corrected the
instrumentation and all seven observed fresh PR workflows passed; merged at
`fb13bfc75d956d76bcf415371bddb53a46852e92`. All five observed post-merge
workflows passed, including canonical CI (50422031331) and both Gitee and
AtomGit synchronization steps (50422031338), restoring the prior mirror-job
failure at this checkpoint. Actual independent mirror content verification,
deployment and product acceptance are not implied.


## Qualified-intelligence routing and composition follow-up · 19 December 2026

Owner directed that qualified intelligence itself, not the model, agent or
application, is the architectural unit. The North Star and engineering rubric
now distinguish that unit from accepted outcomes. Source candidate evidence:
original diagnostic 4/24 → 24/24; separate first-party contrast and follow-up
boundary sets 12/48 → 48/48 and 4/12 → 12/12 through the actual advisory router.
All 84 evidence-free routes have matching capability unions, bounded channels,
required escalation, no verified conclusion or external receipts. A separate
typed integer route verifies a valid assignment and rejects an invalid one.
Bayesian 250 valid fraction-oracle cases, meta 49 selection cases, forecast 30
valid chronological cases retain prior results; malformed input rejection is
33/33, 25/25 and 15/15 respectively. Duplicate UTC-equivalent observations are
rejected rather than silently merged; the observation endpoint discloses its
earthquake subset and returns unjustified status on ambiguity. Two direct
endpoint-function scratch database cases passed; HTTP integration is a CI
regression. Initial route p95 regressed; the final narrow empty-evidence channel optimization
retains both results and separately contained failures, preserves 252/252 route
outputs excluding trace identity, and reduces measured all-case CPU p95 from
795.753 to 341.011 µs in the final repeated paired test. Additional strict
validation cost remains visible; see the
[qualification register](docs/ATOMIC-INTELLIGENCE-QUALIFICATION.md).
These are source-level first-party fixtures, not independent semantic/model,
production performance or product acceptance. The existing #548 MVP, independent
multilingual holdout, whole-chain performance and actual host/runtime
qualification remain open. ABEX/DELL remain parked; no new authority or model.


## Deep reasoning and intelligence-route boundary follow-up · 19 December 2026

[PR #1059](https://github.com/AndrewLamSingapore/orqevia/pull/1059) merged at
`de626901bd687438f400fbe788fca1c3b274f3df`; all six observed PR and five
post-merge workflows passed, including both mirror-sync steps. Canonical
post-merge CI (50423397066) recorded 7,542 passed, 965 subtests passed,
two skipped, eight warnings. Source integration does not establish acceptance.

The next source candidate extends the [existing qualification register](docs/ATOMIC-INTELLIGENCE-QUALIFICATION.md):
84/84 prior plus 30/30 context-boundary and 5/5 2027 job-market routing
fixtures, all 119 advisory capability unions and evidence-free escalations
passed; prior 84 results unchanged apart from trace ID. A new exact Fraction
oracle for extremes exposed 65 incorrect or undefined Bayesian posteriors;
2,662/2,662 correct after subnormal-aware fallback. Meta strategy identity,
requirements, availability and unrounded selection now fail closed; the
separate metacognitive selector rejects malformed availability and budget,
and mutation assurance detects 7/7 introduced faults. 36 duplicate timestamp
aliases retained explicit rejection; malformed pairs reject predictably and
the HTTP forecast sample discloses the read bound/truncation. Actual HTTP
scratch fixtures passed. Across existing tier/direct/capability/skill/
metacognitive routes, 1,639 valid paired decisions retained parity (skill
inventory status deliberately corrected), malformed authorization/availability
and duplicate key inputs fail closed. No new router, service, model, agent,
provider execution or authority. Isolated resource regressions as well as
improvements are recorded; no general semantic, production forecast or MVP
acceptance claim. ABEX and DELL stay parked.

## Lean MVP and qualification candidate · 19 December 2026

Canonical source checkpoints: [#1060](https://github.com/AndrewLamSingapore/orqevia/pull/1060)
closed the specified atomic input/routing regressions (24/24 original routing
cases, 119/119 extended first-party cases; 2,662 exact Bayesian reference checks;
strict meta availability and time-normalized duplicate rejection).
These are scoped source results, not independent general intelligence measures.
[#1061](https://github.com/AndrewLamSingapore/orqevia/pull/1061) and
[#1063](https://github.com/AndrewLamSingapore/orqevia/pull/1063) aligned the
Greater Vision and repository banner: Intelligence in Service of Humanity.
Maximise human benefit. Minimise human cost.

This candidate connects the forecast to the existing DAG, guarded objective
entrypoint, artifact factory and owned God's Eye observation. The measured
historical interval gate failed (6/10 vs 8/10), so no prediction qualification
or independent external attestation is asserted. See
[atomic qualification](docs/ATOMIC-INTELLIGENCE-QUALIFICATION.md).
Authorized operation inputs and notebook conditioning fields are shown directly;
inapplicable controls are disabled with reasons, preserving private-access
boundaries. Public introductions share the same philosophy and practical value.
No new orchestration layer, agent, provider, database, or endpoint is introduced.
Independent product delivery (#548), physical-host acceptance and live service
qualification remain open; ABEX and DELL remain parked. No owner Verified
classification, paid execution or deployment change.

## Native operating-system qualification candidate · 19 December 2026

The existing Windows host receipt and execution authority are retained.
The same host metrics contract now has an opt-in native Windows/Linux/macOS
collector using the existing pinned psutil dependency. One-shot observations
carry explicit OS/host/boot/volume provenance and unknowns. Existing guard
admission checks portable native identity and conservative current capacity
for owned tools/build only; portable inference is not qualified. Owner-only
God’s Eye telemetry projects recorded operations from the current queue ledger,
not live process status. No new service, endpoint, agent, database, dependency
or provider is added. The local Linux isolated native probe completed an actual
bounded process, replay/conflict checks, timeout, stale/boot/OS denial and
owner-scoped receipt rendering; the PWA intelligence suite passed 25/25.
Native CI on Windows/macOS and production independent acceptance remain pending
at candidate submission. ABEX/DELL remain parked; OS installation, privileged
and remote machine operations, external attestation and #548 product delivery
are not established. See [cross-device qualification](docs/CROSS-DEVICE-PARITY-RUNBOOK.md#native-operating-system-qualification).

## Portfolio cleanup and bounded production publication · 23 December 2026 (+08)

- [ORQEVIA #1072](https://github.com/AndrewLamSingapore/orqevia/pull/1072) merged at `e760271125b579ee13b18917cb2e43f859aabb98`: pypdf and Windows-only Transformers dependency source remediation. All six exact-PR workflows and four observed [post-merge](https://github.com/AndrewLamSingapore/orqevia/actions/runs/51198368997) workflows passed. No physical runtime installation or migration; #851 remains a held replacement candidate, #589 retains failed legacy Debian evidence.
- [Authority Engine #383](https://github.com/AndrewLamSingapore/authority-engine/pull/383) merged and Vercel production READY at `081ea30eb33d272916bcfd24515a58e1a5ee7594`. Both mirror pushes passed. [Live public browser evidence](https://github.com/AndrewLamSingapore/authority-engine/actions/runs/51198170625): 184 observations across 52 distinct recorded routes (Chromium/WebKit; 0 failed, 0 concealed/collapsed public material, 0 overflow). [Production recovery](https://github.com/AndrewLamSingapore/authority-engine/actions/runs/51198170904): 12/12 synthetic cases, exact revision before/after; no physical-device or ORQEVIA backend acceptance inferred.
- [VELYQUA #228](https://github.com/AndrewLamSingapore/velyqua/pull/228) security dependency remediation merged at `49873436cdb066857aa6f31537f6456b12c96e66`, then [#219](https://github.com/AndrewLamSingapore/velyqua/pull/219) retired four obsolete scaffolding files with net 295 lines removed. Vercel production READY at `2453c4fd2d18ebcd0cd01b4be2d46f19cca33006`; [post-merge Quality including exact-revision production smoke](https://github.com/AndrewLamSingapore/velyqua/actions/runs/51199132445) passed. #223 and #165 remain unmerged pending migration/independent authenticated recovery acceptance.
- [Profile #226](https://github.com/AndrewLamSingapore/AndrewLamSingapore/pull/226) merged at `1354fd6f48a3f4ca8912e2970b02f825777bdac7`, with daily read-only mirror drift checks instead of hourly; Gitee post-merge verification passed, native AtomGit observation still in progress at this checkpoint.
- Vercel owner project inventory: seven linked projects, all seven latest production deployments READY and exact to respective GitHub main revisions, 105 recent deployment records READY, all attached domains verified. Direct public desktop landing-page observations on all seven rendered without observed horizontal overflow or missing visible images; inactive game screens remain intentionally hidden. No matching error/fatal logs in the inspected 30-minute Vercel window; not an exhaustive security or physical-device audit.

This evidence records bounded source integration and observed public production. No Owner Verified classification, DB migration, physical host resumption, paid execution, provider activation, or independent ORQEVIA predictive/physical acceptance is asserted.
