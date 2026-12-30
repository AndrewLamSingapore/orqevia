# Provider-retirement candidate reconciliation — 31 December 2026

Reconciles existing draft #1087 to qualified main
`c7a245876105aa1d6b05c86bf0112065ece4b19b` without force-push or deployment.
Lam explicitly excluded ABEX from this task. No ABEX or DELL access, operation,
host qualification or production cutover is performed or required for this
bounded repository verification.

## Conflict resolution

- Retain credential-free web search and remove the obsolete unused import.
- Preserve exact nonnegative measured compute units and separate unknown-unit
  counters while retaining the candidate's retirement of monetary reporting.
- Preserve the new context/embedding checks while retiring the obsolete cost
  fields. Reuse the current Academy evaluation/conditioning implementation.
- Keep the already qualified off-host workflow intact: it deliberately runs
  historical source `1878b5cfcffd7fe5061f8ee6a21614ee03f37d34`, whose original
  local-only/zero-cost controls must not be removed on the assumption that the
  pinned binary implements the newer retirement policy.
- Reconcile compute-ledger assertions with the explicitly retired API: monetary
  fields remain absent; technical counters, unknown accounting, one-snapshot
  reads, failed-call ranking and historical raw records remain covered.
- Include the existing substantive retirement suite in canonical CI.

## Retained evidence

The initially reconciled candidate against former main `98c6613b` passed
7,719 canonical tests, 2 Windows-only skips and 3,694 subtests, followed by
120 focused tests and 24 subtests. The combined reconciliation exposed obsolete
monetary-field expectations: first two focused failures, then one remaining
failure in a full run with 7,826 passes. These failures were retained and the
assertions reconciled to the explicit retired-report contract. After correction,
121 focused tests and 5 subtests passed. A final combined canonical rerun and
exact-head repository CI qualify the resulting candidate separately; consult
the PR receipts for their final results.

Deprecation warnings for intentionally retained compatibility fields are not
hidden. No prior failure is recast as a pass. Broad runtime/provider-policy
acceptance, any future release and actual deployment remain separate from
these repository tests. The optional PostgreSQL document-format and selective
specialist/memory candidates remain unchanged and isolated.
