# ORQEVIA master engineering component register — 2026-12-07

Status: source inventory and architecture reconciliation candidate. Not a runtime certification, release authority, live host inventory or replacement for the owning source contracts. No new service, dependency, agent, database, or scheduler is introduced.

## Reproducible baselines

- Canonical ORQEVIA: e9008f7a2eb773cc4bc19588a08ad59943252a6a, 2,044 tracked blobs; full recursive Git tree returned without truncation.
- Authority Engine main: 91c59bac30fb9db7f2cfc5a1c69ad8b7f9b2adf1, 293 tracked blobs.
- Authority Engine PR #234: 94552e58abc2cf3747d6b92dd007cc20633f55d1, 298 blobs.
- Authority Engine PR #235: 674719922be1a75144fd01468cc9dcd84f5628f7, 322 blobs.
- 2,957 file-revision entries, NOT 2,957 unique files. CSV manifests preserve each path, blob SHA and byte count; classification is path-based, not proof of implementation, use or liveness.

## Component register

Legend: S = source inspected; D = source/documentation reference or tree presence; C = separate candidate; H = dated historical evidence; U = current live status unknown. All rows are U for live status unless fresh actual host evidence is attached. No aggregate readiness score.

| ID | Capability | Owning source / contract | Technology or mechanism | Evidence / boundary | Disposition |
|---|---|---|---|---|---|
| 01 | Public product surface | authority-engine src/pages/OrqeviaControl.jsx | React, JavaScript | D; separate from owner PWA | Preserve |
| 02 | Customer Studio | authority-engine PR #235 | Django HTML/CSS candidate, existing React frontend | C; tests scoped to prior head | Qualify and reconcile |
| 03 | Owner interface | app/interface_server.py; clients/pwa | FastAPI, HTML/CSS/JS, PWA | S/D; canonical interface | Preserve |
| 04 | Desktop / mobile / voice | clients/dell; clients/pwa/voice.mjs | Node.js, shared HTTPS PWA | D; physical device test required | Preserve |
| 05 | Identity and transport | app/pwa_sessions.py; app/client_auth.py; deploy/Caddyfile | sessions, HTTPS, Caddy, Cloudflare | D; do not equate customer and owner credentials | Isolate |
| 06 | Logical coordinator | app/direct_entry.py; app/objective_api.py; config/runtime-architecture.json | Python/FastAPI, direct capability handoff | S/D; one logical coordinator | Reuse |
| 07 | Sovereign Intelligence Plane | app/sovereign_plane.py | bounded plans, read-only observations | S; no independent execution authority | Reuse |
| 08 | Agent inventory | config/agent_registry.json | 21 identities, 29 responsibilities | S; model fields unassigned; not evidence of liveness | Preserve |
| 09 | Workflow and jobs | app/workflow_engine.py; app/job_queue.py; app/project_workflows.py | durable queues, SQLite, task contracts | D; current enforcement unmeasured | Reuse |
| 10 | Compute management | app/compute_catalog.py; app/resource_guardian.py; app/background_admission.py | capacity policies; five logical lanes documented | D; lane-wide operation not proven | Qualify |
| 11 | Hyper-Inference | app/hyper_inference/ | 12 reasoning families, 10 channels, 12 in-memory structures | S; advisory, mock proxies in documented skill | Preserve |
| 12 | Cognitive and metacognitive reasoning | app/cognitive_orchestrator.py; app/metacognition.py; app/general_intelligence.py | structured reasoning primitives | S; candidate primitives not AGI | Reuse selectively |
| 13 | Competence / evolution | app/competence_frontier.py; app/evolution_experiments.py; app/phase2_intelligence.py | versioned learning evidence, SQLite candidate kernel | S/D; no self-authorized production change | Preserve |
| 14 | Collective and integration | app/collective_runtime.py; app/collective_intelligence.py; app/supreme_integration.py | scoped contracts, evidence, repair | S/D; no competing coordinator | Reconcile |
| 15 | Fabric registry | app/fabric_registry.py; app/fabric_runtime.py | 36 contracts; 43 named operations documented | S; runtime verification per fresh receipt | Reuse |
| 16 | Tool and MCP Fabric F09 | app/fabric_runtime.py | fixed invoke_tool allowlist | S; only geo.distance and mlp.reference in inspected contract; actual MCP installations unknown | Inventory before expansion |
| 17 | Connector SDK | app/connector_sdk.py | Sink declarations, connector registry, legacy adapter | S; no automatic authority from discovery | Reuse |
| 18 | CLI toolchain | scripts/orqevia.ps1; scripts/; clients/local_ai/ | PowerShell, Python, JS, CMD | S/D; 138 script files not 138 independent CLIs | Inventory and qualify |
| 19 | AI Scaffolding Engine | app/scaffolding.py | Python, specification validation, file artifacts | S; 8 generators plus repair planner; no automatic deployment | Primary reuse candidate |
| 20 | Artifact and Activity Pocket Factory | app/artifact_factory.py; app/activity_pockets/ | versioned manifests, SQLite, bounded workflows | D; historical controlled tests; live unknown | Reuse |
| 21 | Academy and Library | app/academy.py; app/agent_registry.py; app/agent_coaching.py | training and assessment records | S/D; no fabricated competence | Preserve |
| 22 | Skills | skills/manifest.json; SKILLS.md; app/skill_router.py | 13 documented registry packages; advisory | S/D; Hyper-Inference qualified in dated record, other listed entries draft | Reconcile |
| 23 | Notebooks and memory | app/agent_notebooks.py; app/hybrid_memory.py; app/memory.py | SQLite, scoped persistent records | D; recovery verification needed | Preserve |
| 24 | Knowledge and retrieval | app/local_knowledge_service.py; app/onnx_embedding.py; app/rag_grounding.py | FAISS, MiniLM, ONNX, cited RAG | D; source attribution and current runtime tests | Reuse |
| 25 | Model providers | app/model_gateway.py; app/local_inference_policy.py; app/openai_deepseek_providers.py | Ollama, optional DeepSeek and other governed adapters | S/D; no provider activation or spending authorized | Preserve offline mode |
| 26 | PIF | app/pif/ | probabilistic models and validation | S/D; optional, default disabled in documented contract | Independently qualify |
| 27 | MEL | app/mel/ | model efficiency inventory, ONNX/NumPy optional benchmarks | S/D; optional, default disabled in documented contract | Independently qualify |
| 28 | God's Eye | app/orqevia/ui.py; app/orqevia/intelligence_api.py; app/orqevia/static/gods-eye/ | FastAPI, JS, MapLibre, geospatial/RAG | S/D; observations are not worldwide live coverage | Preserve owner boundary |
| 29 | UIEF | app/uief.py | 15-dimensional measured scorecard | S; not a score of all agents or apps | Reuse evaluation principles |
| 30 | Evidence and Trust | app/evidence_product.py; app/trust_fabric_v1.py; app/action_records.py | SHA-256, Ed25519, receipts, SQLite/JSONL | S; synthetic trust reference, no blockchain or financial activation | Preserve |
| 31 | Security and authority | app/host_guard.py; app/sink_guard.py; app/action_harness.py; app/failsafe.py; app/wasm_sandbox.py | scoped control, Wasmtime, historical compatibility | D; distinguish retired universal gates from current scoped enforcement | Reconcile |
| 32 | Operational data | app/postgres_intelligence.py; deploy/geospatial/ | SQLite and opt-in PostgreSQL knowledge/observation adapters | S/D; no automatic migration | Reuse and qualify |
| 33 | Customer data | authority-engine PR #234 and #235 | self-hosted Supabase candidate; Django/PostgreSQL candidate | C; one authoritative identity/data architecture after comparison | No live migration |
| 34 | Offline and recovery | app/offline_survival.py; app/production_survival.py; scripts/docker_cold_backup.py | checkpointing, backup, recovery | D; fresh off-device restoration unknown | Qualify |
| 35 | Deployment and observability | Dockerfile; docker-compose.yml; deploy/otel-collector.config.yaml; config/runtime-architecture.json | Docker, Compose, OpenTelemetry | D; 9 declared service roles and 3 native roles, not process count | Preserve service separation |
| 36 | Test and source assurance | tests/; .github/workflows/; scripts/run_canonical_ci.py | pytest, Ruff, Playwright, GitHub Actions | D/H; 395 test-directory files not test cases | Exact-head qualification |
| 37 | Media and research | app/media_generation.py; app/higgsfield_media.py; app/fabric_research.py | governed provider APIs, reviewed sources | D; optional external entitlements | Preserve without activation |
| 38 | Portfolio handoff | app/product_handoff.py; app/portfolio_relay.py; contracts/portfolio-contracts.manifest.json | versioned inter-product contracts | D; each product retains data/source ownership | Preserve |

These numbered rows are an audit taxonomy, not 38 containers or a new runtime architecture. Every source path in the two CSVs remains accounted for even where no individual functional classification has yet been established. Historical/parked implementations must not be activated or deleted merely to align with this register.

## Verification and ownership

For each component extend the record with actual owner, exact source revision, active entrypoint, dependencies, security boundary, configuration provenance (no secrets), execution tests, dated observed runtime identity, evidence receipt, recovery test, deployment status and disposition. Use UNKNOWN rather than infer from names or registration. The canonical source state, current host checkpoint and owning product evidence remain authoritative. Do not promote historical evidence to current status.

## Priority reconciliation

P0: existing scaffolding versus new creation engine; authoritative data/identity comparison; installed CLI and MCP inventory; owner/customer credential separation; independent intelligence portability; actual runtime source binding.
P1: capability coverage, Fabric receipts, skills and learning qualification, recovery, versioned application artifacts, accessibility and responsive browser evidence.
P2: instructor presentation and public claims using actual pinned technology versions and source/test/runtime distinctions.

## Source references

- ORQEVIA-CURRENT-STATE.md and docs/ESTATE-SWEEP-20261106.md
- docs/TOTAL-INTEGRATION-ARCHITECTURE.md
- docs/FABRIC-CONTROL-PLANE-20261024.md
- docs/tooling-20261019/TOOLING_INVENTORY.md
- docs/LEGACY-IDENTITY-RETIREMENT-20261205.md
- SKILLS.md and pyproject.toml
- https://github.com/AndrewLamSingapore/authority-engine/pull/234
- https://github.com/AndrewLamSingapore/authority-engine/pull/235

For course presentation use both ORQEVIA component names and upstream technology names, with explicit actual/proposed distinctions. The new customer platform is an extension, not a replacement. No new infrastructure expenditure, migration, live deployment or physical-host modification is authorized by this audit.
