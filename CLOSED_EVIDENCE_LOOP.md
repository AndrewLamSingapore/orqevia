> Portfolio status authority: [STATUS.md](https://github.com/AndrewLamSingapore/orqevia/blob/main/STATUS.md) in the ORQEVIA repository. This document describes this repository only; it cannot override the canonical architecture or establish live deployment status.

# Closed Evidence Loop

The repository now implements the complete bounded software path:

1. The Portal emits a versioned ExperimentCandidate.
2. ORQEVIA validates and persists an ExperimentSpec.
3. VELYQUA records explicit observation-only owner approval and attributable evidence.
4. VELYQUA's ordered transactional outbox sends authenticated version 1.0 events to ORQEVIA.
5. ORQEVIA validates identity, account ownership, state order and provenance; stores events idempotently; and produces a deterministic evidence summary.
6. ORQEVIA's result outbox returns authenticated versioned results to The Portal.
7. The Portal persists only monotonic results and attaches them to matching graph nodes.

Scientific support is never inferred from observation counts. Results state only protocol status and whether attributable evidence was collected. No result authorizes dosing, medication, diagnosis, mains switching, device control or autonomous livestock care.

Runtime secrets are configuration only:

- ORQEVIA_INTEGRATION_TOKEN authenticates VELYQUA events and administrative flush requests.
- PORTAL_RESULT_URL is the exact Portal result endpoint.
- PORTAL_RESULT_TOKEN authenticates ORQEVIA results at The Portal.

Until the persistent ORQEVIA host and the corresponding Portal environment variables are configured and verified, repository completion does not imply a running production loop.
