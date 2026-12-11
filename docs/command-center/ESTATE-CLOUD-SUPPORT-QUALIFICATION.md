# God's Eye and Cloud Support — phased qualification

## Scope and authority
Retain the canonical /pwa/ interface, existing identity and trusted sessions, read-only God's Eye observations, local-first operation and existing mission execution authority. This source candidate does not require a host to be online, grants no new authority and does not provision cloud resources. Host acceptance is separate and deferred until access is available. No host polling, restart or wake action is part of this batch. Preserve exclusions and the existing background admission policy.

## Source increment
The Live systems workspace gains an estate and cloud support panel. It reuses the authenticated telemetry projection and its freshness rules, uses existing navigation to services, Intelligence, capability inventory and Missions, and distinguishes incomplete coverage from observed coverage. Repository runtime and cloud execution remain unverified. No external request, frontend credential, new polling loop, provider SDK or new coordinator is added.

## Target operational architecture
- Estate registry: discover source repositories and deployments, owner and dependency contracts; revision identity is not runtime health.
- Cloud inventory: qualified read-only adapters for existing hosted surfaces first; optional Azure, AWS or China-native providers only under separately approved account, partition, region, cost and identity constraints. Reuse labs/csd/infrastructure/cloud_qualification.py. No provider is a prerequisite of PWA access.
- Evidence contract: scope, subject, source identity, sample timestamp, TTL, collection status, reason, revision, coverage, evidence pointer. Missing data remains unknown; stale child observations cannot be renewed by a parent response. Discard prior session responses.
- Cloud support UX: compute, network/DNS/TLS, storage, backups, identity, security, CI/CD, observability, cost and recovery. Each domain exposes only its qualified observations, with drill-down to evidence and the native provider console as appropriate. Support cases require explicit scope and redact private information.
- Incidents: detect, triage, establish observed impact, propose hypotheses, hand off through existing mission authority, independently verify recovery. Read-only dashboard never directly mutates resources.
- Availability: split planned maintenance, unavailable observations, actual failure and unauthorized access. A parked host is not a failed service unless supported by evidence. Independent cloud execution requires an isolated qualification and tested recovery. Never infer success from source or registration.
- UI: consistent existing tokens, responsive progressive disclosure, native focus/keyboard semantics, accessible text status labels, no decorative polling or motion. Preserve existing geospatial and Intelligence paths. Qualify English and Simplified Chinese, mobile and desktop.
- Estate integration: start with read-only GitHub source and public release evidence, then authenticated hosting/edge collectors, then separately qualified cloud execution, then host runtime reconciliation when available. Products retain their own state and release gates.

## Acceptance gates
1. Source review and existing PWA tests including health-observation-tests.mjs.
2. Validate shell version coherence and asset shipping; no regressions in current views, back/refresh, authentication or offline behavior.
3. Browser acceptance at 390/820/1440 pixels, keyboard, contrast, reduced motion, both languages, mobile safe areas, no overflow.
4. Validate each new collector independently: permission denial, timeout, stale evidence, mismatched source, incomplete coverage and cross-account isolation.
5. Cloud qualification: approved account/region/budget, short-lived identity, isolated workload, cost limits, independent execution receipt and cleanup/restore evidence. No paid resource is provisioned by this source candidate.
6. Host acceptance and cutover remain outstanding; preserve preimage and rollback path.

No 10/10 UX, operational readiness, live provider connectivity, independent cloud execution or host acceptance is claimed by this source increment.


## Off-host collector candidate
Run explicitly from the repository root with Python and a locally supplied JSON mapping of full repository names to Vercel project IDs (or null for targets outside Vercel):

```sh
python -m scripts.estate_cloud_observation --owner OWNER --team TEAM_ID --inventory /path/to/inventory.json
python -m unittest discover -s tests -p test_estate_cloud_observation.py -v
```

Supply ORQEVIA_ESTATE_GITHUB_READ_TOKEN and ORQEVIA_ESTATE_VERCEL_READ_TOKEN through the operator's approved secret mechanism, not command arguments, source files, screenshots or output. Qualify least-privilege credentials separately. Never commit private inventories or collected private data. No cloud resource creation, scheduling or provider mutation is performed. Exit code 0 means a bounded observed report (not certified coverage or operational success), 1 means partial observations, 2 means invalid configuration or unavailable credentials. The report can be generated off-host; it is not yet connected to a trusted PWA endpoint. A future authenticated, read-only projection must enforce audience, freshness, collector identity and schema, reject untrusted/expired reports, and preserve the existing session and mission authority. Until that gate passes, the dashboard must not present collector output as live telemetry.

Synthetic tests cover source matching, drift, missing production pointer, unavailable inventory, racing source, unmapped targets and invalid configuration. Live adapter qualification and periodic operation remain outstanding.
