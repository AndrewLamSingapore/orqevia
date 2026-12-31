# Orqevia source reliability assessment — 2026-12-31

Baseline: `22eed96269b141618b61fa19750962404f072c52` (canonical main, rechecked through GitHub).
Candidate branch: `fix/source-reliability-audit-20261231`.
Scope: source inspection, isolated offline integration, deterministic failure/recovery tests and browser fixtures. This is not evidence of a deployed upgrade or ABEX health.

## Outcome and method

The application inventory contains 295 Python files and 76,577 lines under `app` at the baseline. Inventory and static checks cover the application; detailed behavioral review concentrates on database lifetime, provider request preflight and artifact validity. This is a bounded engineering assessment, not a proof that every possible defect has been eliminated.

The objective is deterministic connection release, controlled pre-dispatch rejection of invalid requests, and trustworthy structural artifact receipts. Existing database paths, transaction behavior, permissions, schemas, retry rules, identity inventory and rollback data remain compatible. No migration, provider activation, paid inference, model download, host mutation or production cutover is part of this batch. The existing protected safety mechanisms remain unchanged.

## Findings and remediation

| Priority | Weakness | Consequence | Remediation / status |
| --- | --- | --- | --- |
| High | Raw SQLite connection context managers commit or roll back but do not close their connections. | Repeated polling and store calls can retain handles and resources until garbage collection; errors also defer cleanup. | FIXED in 55 owned scopes: 47 store scopes and eight direct read-only observations. Shared `owned_connection` closes after transaction exit; immediate transactions reuse it. |
| High | Provider timeouts accept booleans; very large integers raise `OverflowError`; output budgets accept non-integer numbers or raise uncontrolled type errors. | Invalid values can reach dispatch or escape the application's normal failure contract. | FIXED: exact numeric timeout types, finite positive validation with overflow handling, exact positive integer output budgets and `pre_execution=True` failures. Fallback uses the same timeout validator. |
| Medium | Unpaired Unicode surrogate text raises an uncontrolled encoding error during context-budget calculation. | A malformed request fails outside the normal provider error contract. | FIXED: rejected as `INVALID_MESSAGES` before transport. |
| High | JSON artifact creation accepts duplicate keys and non-finite numbers while declaring structural validation. | Consumers can interpret contradictory keys differently or receive values outside interoperable JSON. | FIXED: reuse the existing strict JSON parser, with fence normalization disabled. Valid large JSON retains its original bytes and existing size allowance. |
| Medium | Missing or malformed artifact type/location/digest metadata can raise `KeyError` or `TypeError`. | Corrupt delivery records escape the controlled validation failure path. | FIXED: validate type and use controlled location/integrity checks. Existing traversal, symlink, byte count and digest protections remain. |
| Medium | Very large workflow, memory and queue modules concentrate branching and coupling. | Reviews and future changes carry a larger regression risk. | MONITOR: retain compatibility and address demonstrated seams incrementally; a wholesale rewrite has no measured benefit established by this audit. The new ownership helper removes repeated lifecycle mistakes without adding a subsystem. |
| Medium | A source checkout and passing fixture tests do not establish the installed host revision or a real customer outcome. | Source health can be mistaken for live readiness. | EXTERNAL: deployment and ABEX runtime remain unverified in this source-only batch. |

The connection fixes cover workflows, notebooks, behavior profiles, debate records, model registry, outcome metrics and release-gate records, plus interface, objective, provider-usage, fabric, depot and survival observations. The release decision rules and survival state machine are unchanged; only local connection lifetime changes. Model registry connection construction now reuses `connect_rows`, retaining its timeouts and foreign-key policy and gaining cleanup if initialization fails.

The protected FAILSAFE implementation was not edited. Its remaining raw connection-context pattern warrants a separate safety-scoped lifecycle review; this report does not claim a complete ownership conversion of every application store.

## Regression evidence

The same final 58 boundary/artifact tests were executed against a detached worktree of unchanged baseline main and the candidate:

- Baseline: **34 failed, 24 passed**.
- Candidate: **58 passed**.
- There are 47 added parameterized regression cases across the new boundary suite and artifact tests. Some characterize already-correct negative paths.
- Connection tests retain connection references so garbage collection cannot conceal missing closure. They exercise repeated reads, missing records and SQL failure; existing storage tests also cover commit, rollback, interruption, foreign keys and writer exclusion.
- Provider tests use no live provider. Invalid timeouts are rejected before fallback authorization, and invalid budgets/Unicode are rejected before transport.
- Artifact tests cover duplicate/non-finite JSON, malformed/missing receipt fields, unchanged valid large JSON, tampering and symlinks.
- The new boundary suite is registered in the canonical CI runner.

Additional local checks:

- Focused workflow/notebook/provider/storage run: 148 passed, two subtests passed.
- Expanded store/parser run: 154 passed, two subtests passed.
- Observation/API integration run: 108 passed.
- Final provider/configuration/registry compatibility run: 127 passed, ten subtests passed.
- Rollback plus boundary/artifact/registry recheck: 71 passed, one platform skip.
- Whole-application Ruff static checks, changed-file lint and new-file formatting: PASS.
- Canonical source validation: PASS across 2,309 files and 575 JSON files; zero findings from its documented credential-pattern scan.
- Source component integrity: PASS; five components and 21 registered identities.
- Python dependency audit: no known reported vulnerabilities across 48 resolved packages. This is advisory coverage, not a security guarantee.
- PWA unit tests: 186 passed.
- Final canonical regression: 8,101 passed, 3,694 subtests passed, two Windows-only skips, one upstream test-client deprecation warning; no failures.
- Chromium browser fixtures: 61 passed (Chromium desktop/mobile fixture flows).

An initial broad run had 8,092 passing tests and 3,694 passing subtests, with two rollback failures caused by the shallow checkout lacking historical commit `b171253566e7c879283d2aacf699ae6c1ec8988e`. The exact commit was fetched without modifying retained history; rollback rechecks then passed. The initial evidence remains in the saved recovery package.

The normal browser download endpoint rejected this environment. Chromium verification uses the pinned `@sparticuz/chromium@158.0.1` executable with Playwright 1.65.0. Browser tests use the repository's fixture server; they do not prove production backend or host behavior. Firefox/WebKit and native Windows-only cases are not qualified by this Linux run.

## Publication and recovery

Publish one consolidated PR against the baseline and await the genuine required `status-authority` and `quality` checks. No branch protection changes or forged statuses are permitted. Only Lam may mark consequential outcomes Verified. This source audit does not merge the separately published reusable-feedback changes or assert completion of their seven-app rollout.

No schema or data migration is necessary. To withdraw this candidate before merge, leave it unmerged. If later released, revert this batch through the normal review process and restore the approved deployment revision; retain existing database files. The recovery archive contains the exact patch, source bundle, test results, dependency audit, environment inventory and resume instructions. Resume by verifying the published branch head and CI, rather than assuming that saved source has been deployed.

Execution bounds: one local audit branch; no delegated agents; deterministic tests and mocks; no live inference or spending. Heavy canonical runs are sequential. Stop conditions are completion of the scoped regressions, publication, durable save, or an explicit external-access/safety boundary.
