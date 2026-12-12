# ORQEVIA status pointers

Read [the current source state](ORQEVIA-CURRENT-STATE.md) and
[the consolidated sweep](docs/ESTATE-SWEEP-20261106.md).
Source checks are not runtime verification. The [source lifecycle boundaries](ORQEVIA-CURRENT-STATE.md#source-lifecycle-boundaries) distinguish supported source, qualification candidates and historical handovers. Dated entries below are evidence at their stated revision, not a production inventory or a current blocker register.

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
