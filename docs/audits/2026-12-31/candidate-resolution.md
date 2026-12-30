# Candidate resolution — 31 December 2026

## Scope and baseline

Owner requested independent improvement and resolution of pending candidates.
Baseline: `98c6613bd2cf3fe12e14c1ed3685dad782742abd`. Nineteen open PRs were
inspected, including their exact head check runs. One consolidated source batch
is delivered through existing PR #1137. No private host, production cutover,
paid inference, provider activation or data migration is part of this batch.

Objective: combine compatible correctness repairs, qualify the resulting
source, preserve recovery and historical evidence, and identify the remaining
experimental acceptance dependencies. Stop at failed checks, conflicting remote
updates, unavailable host authority or unqualified consequential changes.

## Consolidated source candidates

| PR | Included behavior |
| --- | --- |
| #1109 | Reject contradictory capability identities before ranking |
| #1110 | Restore SQLite from the same byte snapshot whose checksum was verified |
| #1111 | Reject invalid context freshness and malformed queued embeddings |
| #1112 | Preserve unknown compute counters separately from measured subtotals |
| #1113 | Protect graph subjects against generated identity collisions |
| #1114 | Classify immutable event replays without reserving the SQLite writer |
| #1115 | Hash and parse the same strict candidate-receipt bytes |
| #1091 | Reuse Academy evaluation and require current bound educational evidence |
| #1121 | Retain anonymous public mirror parity verification and dated observations |
| #1122 | Non-force main/approved-tag synchronization with exact read-back |
| #1134 | Retain disposable off-host staging/recovery workflow at its explicit pinned source |
| #1136 | Reject overflowing JSON numbers and close owned contribution-ledger connections |
| #1137 | Reject invalid circuit clocks without losing permits or recovery state |

These are source changes, not proof of production readiness or general learning
proficiency. #1134 intentionally tests its recorded runtime source
`1878b5cfcffd7fe5061f8ee6a21614ee03f37d34`; it must not be described as a test
of the newly combined runtime. Public mirror tags and binary/LFS parity are
separate from main-ref equality.

## New defects found while resolving the batch

- `uv sync --locked --group dev` failed on baseline: the declared PDF dependency
  was `pypdf==7.4.2`, while `uv.lock` still specified `6.21.4`. Regenerated only
  that package and its requirement/artifact records. Locked installation and
  `uv lock --check` now pass.
- Tooling CI used `uv sync --frozen`, which installs without validating lock
  freshness. Changed it to `--locked` so dependency drift fails visibly.
- Compute-ledger, immutable-replay and mirror-sync suites were absent from the
  canonical named test list. Added them alongside the contribution-ledger suite
  contributed by #1136. No required existing suite was removed.

## Qualification

Combined offline canonical suite: **8,040 passed, 2 skipped, 3,694 subtests
passed**, in 172.76 seconds. The skips require native Windows exclusive handles
and NTFS junctions. One upstream Starlette HTTPX deprecation warning remains.
The three newly registered suites are also run separately before publication.
Exact-head GitHub CI remains authoritative for its own result.

Source integrity: PASS, 5 component checks and 21 registered identities;
29 owned responsibilities preserved. Ruff baseline and changed-file checks,
new-file formatting, PWA Academy JavaScript syntax, and whitespace checks pass.
No host performance, live model quality, customer acceptance or production
deployment is established by these checks.

## Retained candidates and dependencies

| PR | Disposition and concrete remaining qualification |
| --- | --- |
| #1116 | Retain isolated memory optimization. Existing paired measurements show higher retained allocations and approximately 10% higher RSS for the intermediate corpus; actual intended corpus/profile headroom is unqualified. The combined batch retains main's memory implementation. |
| #1117 | Closed as superseded after its seven correctness candidates merged through #1137. The memory optimization remains separate; original branch/history retained. |
| #1118 | Retain selective-specialist experiment. Its deliberately omitted-role trials scored 0/20 correct; explicit role selection is not independently task-qualified. |
| #1120 | Retain coverage/admission/recovery experiment. No production coverage receipt, actual held-out model qualification or whole-workspace consistency evidence exists. Default-off behavior remains. |
| #1083 | Retain document-revision persistence candidate. Optional PostgreSQL remains parked; disposable revision-1 to revision-2 migration, RLS/native-extension integration and rollback qualification are still required. No Docker executable is available in this execution environment. |
| #1087 | Retain broad external-provider/cost retirement separately. Reconciled its actual current-main web-search import conflict in an isolated worktree; combined compatibility and consequential operational acceptance remain separate. Historical checks are preserved rather than treated as current combined acceptance. |

Only Lam may assign the Owner-reserved Verified classification. No such
classification is changed. ABEX runtime acceptance requires authorized actual
host access; DELL remains parked. Preserved draft branches, original adverse
benchmarks, signed evidence and historical records must not be deleted to make
the pending count appear smaller.


## Published result and current task boundary

Thirteen compatible PRs merged through #1137 at main
`c7a245876105aa1d6b05c86bf0112065ece4b19b`. Exact-head GitHub CI ran the
newly registered suites as well: **8,051 canonical tests, 3,694 subtests and
183 browser tests passed**. Two native-Windows-only tests were skipped. All
26 observed checks completed without failures; the CodeQL aggregate was neutral
with its individual language analyses successful.

Mirror run `52864150011` verified exact main and both approved portable release
tag refs on Gitee and AtomGit. These refs do not establish LFS/release-binary
parity or runtime deployment.

#1117 closed as a duplicate, leaving five qualification drafts. #1087 has
subsequently been reconciled to this main revision; its current exact-source
regression and CI receipts live on that existing PR. Original failures and
historical receipts remain preserved.

Lam explicitly instructed **skip ABEX** during this task. ABEX operation and
acceptance are excluded, rather than treated as unfinished work in this bounded
repository/publication batch. Other actual model-quality, resource-profile,
parked PostgreSQL migration and consequential policy-review requirements remain
visible on their retained candidates. No Owner-only Verified classification was
changed.
