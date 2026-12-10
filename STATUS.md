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
