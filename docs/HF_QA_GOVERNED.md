# Retired external HF QA

Both `DIRECT_HF` and `HF_ROUTER` execution have been retired. The legacy
`POST /api/compute-queue/hf/qa` endpoint retains its owner-authentication and
request-shape checks, then returns HTTP 410. Neither route reads credentials,
creates reservations, dispatches a provider request, nor invokes a fallback.
Legacy spending inputs cannot reactivate either route.

Existing queue rows and historical evidence are retained without recalculating
charges. Unsettled historical requests retain ownership until trusted cleanup
is recorded. Read-only HF observation reports policy readiness and technical
provenance only; it is not provider health, independent quality verification,
or authorization to dispatch.

The pure context/span and provider-identity validators remain available for
historical validation. A source span alone does not verify factual correctness.
Local task execution is unaffected. No external route may be enabled without
separate authorization and independent qualification.
