# Portfolio Release Intelligence — proposed release contract

Status: policy candidate; no runtime enforcement or release authorization is implied. Extends the historical portfolio release evidence without replacing product-specific gates or the existing STATUS authority.

## Inventory (authenticated snapshot, 2026-12-10 SGT)

| Repository | Vercel project | Governance PR |
| --- | --- | --- |
| authority-engine | authority-engine-app | #250 |
| the-portal | the-portal | #172 |
| living-worlds | living-worlds | #123 |
| velyqua | velyqua | #167 |
| velyqua-website | velyqua-website | #45 |
| sky-tablet | sky-tablet | #59 |
| maxwell-operations-toolkit | maxwell-operations-toolkit | #22 |
| orqevia | none observed | n/a |
| AndrewLamSingapore | none observed | n/a |
| lam-flask-portfolio | none observed | n/a |

Rediscover all accessible owner repositories and Git-linked projects on each qualification; this snapshot is not an allowlist or evidence of future coverage. Unknown mappings, missing pages or inaccessible repositories block portfolio-wide qualification. Non-Vercel targets require their own appropriate release contracts; never assume no hosting elsewhere.

## State machine

DETECTED -> CLASSIFIED -> QUALIFYING -> QUALIFIED -> STAGED -> VERIFIED -> PUBLISHED -> OBSERVED. Any missing, failed, stale, ambiguous or conflicting evidence yields HOLD. Documentation-only and identical release inputs yield NO_DEPLOY when proven not to affect public output. A safety or security emergency is still subject to appropriate qualification. Merge is not publication.

## Required gates

1. Identify exact repository, protected branch, immutable source SHA, target environment, reviewed change scope and product-specific required checks. Require current-head CI with completed successful required jobs and resolved blocking review findings; missing check evidence is not success.
2. Verify deterministic build inputs, dependency locks, applicable security scans, build and relevant test reports; identify artifact digest and deployment intent. No secrets in public receipts or logs. Preserve existing product-specific and owner gates; do not create an alternative path around them.
3. Compare intended release inputs and deployed SHA/digest. Batch compatible changes; do not deploy for internal-only or duplicate changes. Public-facing content changes can require release even when code is unchanged.
4. Check provider quota and cost before any deployment. If unavailable, hold; no paid capacity, paid generation, retries against an active rate limit, or quota circumvention. One serialized release queue per environment with deduplication by repository, target and artifact digest. Revalidate on any source or policy change.
5. Stage an exact qualified production artifact without assigning live domains when supported; run applicable real mobile/desktop, accessibility, security-header, functional and content-evidence acceptance. Promote only that verified artifact; no unchecked rebuild. Preserve a known-good rollback target and explicitly deny rollback to retired content unless separately owner-authorized.
6. Verify public alias, deployment ID, source SHA/digest, live route/media behavior and runtime health after publication. If post-release checks fail, hold additional releases and follow the product rollback procedure.
7. Record timestamped receipts for each decision (repository, source SHA, target, evidence links, policy version, classification, checks, quota result, artifact/deployment IDs, public observations and limitations). Public claims may use verified facts only; unknown is unknown. Distinguish engineering, hosted and independently verified evidence.

## Initial implementation milestones

- PRI-001: reconcile seven policy PRs and verify disabled automatic Git deployments without issuing a test deployment solely to prove the setting.
- PRI-002: implement read-only discovery and a fail-closed qualification receipt, with full inventory reconciliation and tests for missing/stale/failed checks and unexpected repositories.
- PRI-003: add change-impact classifier, release-input fingerprint, deduplication and serialized queue with deny-by-default spend controls. No external mutation in test fixtures.
- PRI-004: add protected publication adapter with least privilege, exact artifact staging, verification, promotion, rollback safeguards and auditable approvals. Explicit owner policy must authorize any live action.
- PRI-005: verify Authority Engine film retirement on public routes and old media endpoints; do not resume film publication until all release gates are satisfied.
- PRI-006: connect Living Film to verified public engineering evidence; no mandatory paid cinematic service; target measurable mobile/desktop UX acceptance rather than asserting a subjective 10/10 score.

Acceptance targets: zero avoidable deployments, zero mandatory paid cinematic services, full discovered repository coverage, all public claims tied to evidence, and tested controlled publication. These are targets, not measured achievements. No provider credentials, deployment calls, billing changes, or runtime claims in this policy candidate.
