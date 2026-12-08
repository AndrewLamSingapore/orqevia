# ORQEVIA — Studio and existing intelligence integration boundary

Decision date: 2026-12-07. Status: architecture contract for isolated qualification; not a deployed integration.

## Preserve the existing estate

The canonical intelligence repository is AndrewLamSingapore/orqevia. Its current source state preserves 21 agent identities and 29 owned responsibilities, direct capability handoffs and one logical coordinator. The existing Fabric control-plane documentation records 36 contracts and 43 named operations; these are catalog counts, not live availability. God's Eye is the existing intelligence/observability interface. Keep each in its owning repository. Do not introduce another coordinator, clone the agent registry, rename frozen identifiers or replace the canonical owner interface. Historical PRIME identity retirement remains in force.

The customer prototype in authority-engine is not the canonical owner PWA. Its new Studio, Identity and Data services must not overwrite the existing FastAPI services, data, devices, credentials, models or deployments.

## Integration pathway

1. Studio accepts a customer-owned declarative application request and validates its shape, size, identity and expected generation/revision.
2. A narrow provider-neutral boundary may dispatch a bounded capability request to a separately qualified intelligence deployment. The existing logical coordinator chooses relevant capabilities; no mandatory all-agent run.
3. Agent and Fabric contracts, version and actual execution provenance remain owned by the intelligence service. Registration never proves availability or grants execution rights.
4. The resulting declarative specification is treated as untrusted, revalidated by Studio and stored through its existing owner-scoped transaction and revision mechanisms. No model-generated executable code is run by this initial integration.
5. God's Eye may receive minimal redacted execution metadata for authorized owner operations. Do not forward customer prompts, payloads, email addresses, credentials or private records into shared telemetry by default. Customer views show only their own job status; no access to owner control plane.

## Availability and authority boundaries

- Deterministic template creation, records, archive, restore and JSON export remain usable if the intelligence deployment is unavailable. Report unavailable rather than fabricate agent output.
- No public endpoint may forward the existing owner credential, arbitrary commands, tool selectors, URLs, model paths or financial instructions. Existing owner-only APIs remain owner-only.
- Do not require ABEX or DELL to be online for customer access. An independently hosted intelligence deployment would need its own explicit authorization, measured capacity, provider configuration and verification.
- No new mandatory provider, paid infrastructure, physical host changes or existing Supabase database changes. No activation of historically parked workloads or excluded integrations.
- Preserve multiple service containers and existing inference service roles; no assumption that 21 agents require 21 containers.
- Choose one authoritative customer identity/data architecture after equivalent security and portability tests. PR #234 is the local Supabase evaluation; PR #235 uses Django/PostgreSQL. Neither is an authorization to migrate production.

## Required integration acceptance

- Source-pinned registry and capability contract compatibility; no invented agent identities.
- Tenant A/B and anonymous denial, verified delegation scope and credential separation; reject unknown operation and oversized/invalid result.
- Provider unavailable, timeout and cancellation: no lost application or false completion, no silent provider or cost fallback.
- Idempotency, bounded retries, stale revision rejection, durable receipt and restart recovery.
- Validate every generated specification using the existing application schema before saving; no arbitrary code execution.
- Owner-only God's Eye metadata projection, provenance, freshness, redaction and explicit unknown/unavailable states.
- Measured end-to-end desktop/mobile UX and accessibility review; 10/10 target remains unqualified.
- Independent Linux canary and recovery evidence prior to deployment; compare all existing owner journeys for regression.

## Academic attribution

Use ORQEVIA Studio (React existing frontend; Django HTML/CSS candidate), ORQEVIA Intelligence (existing Python/FastAPI coordinator and capability routing; Python/Django customer gateway), ORQEVIA Fabrics (existing versioned capability adapters), God's Eye (FastAPI, JavaScript/CSS, geospatial and retrieval services), ORQEVIA Data (PostgreSQL), ORQEVIA Core (self-hosted Supabase candidate), optional Ollama/DeepSeek, Docker and GitHub Actions. Identify implementation and tested versions separately. Credit original orchestration, integration and product design without claiming authorship of upstream tools. Do not claim 21 agents are active without host evidence.

## Source evidence

- https://github.com/AndrewLamSingapore/orqevia/blob/main/ORQEVIA-CURRENT-STATE.md
- https://github.com/AndrewLamSingapore/orqevia/blob/main/docs/ARCHITECTURE_V1.md
- https://github.com/AndrewLamSingapore/orqevia/blob/main/docs/FABRIC-CONTROL-PLANE-20261024.md
- https://github.com/AndrewLamSingapore/orqevia/blob/main/docs/FABRIC-INTEGRATION.md
- https://github.com/AndrewLamSingapore/orqevia/blob/main/docs/ORQEVIA_INTELLIGENCE.md
- https://github.com/AndrewLamSingapore/orqevia/blob/main/deploy/product-runtime-v1.json

Source documentation does not establish live agent health or deployed versions. This contract does not modify the intelligence repository or enable remote execution.
