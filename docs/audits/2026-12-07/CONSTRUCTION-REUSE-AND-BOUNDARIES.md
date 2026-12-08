# Construction and data architecture reconciliation — 2026-12-07

Source inspection only; no runtime changes. Baselines: canonical e9008f7a2eb773cc4bc19588a08ad59943252a6a; Authority Engine main 91c59bac30fb9db7f2cfc5a1c69ad8b7f9b2adf1; Studio candidate 674719922be1a75144fd01468cc9dcd84f5628f7.

## Existing construction paths

| Boundary | Source | Actual responsibility |
|---|---|---|
| Canonical owner workspace | app/local_knowledge_service.py POST /scaffold -> app/workspace_capabilities.py scaffold | Bounded project and verification candidate generation; returns files and fingerprint, explicitly not executed |
| Existing Python generator | app/scaffolding.py | Eight generators, repair planner, optional file materialization, generated-artifact manifest |
| Existing artifact factory | app/artifact_factory.py; app/artifact_delivery.py | Separate artifact delivery mechanism; reuse after contract comparison |
| Existing workflow factory | app/activity_pockets/factory.py | Reusable activities, tools, training and evidence |
| Existing public creation engine | authority-engine/src/lib/orqevia-creation-engine.mjs | Keyless fixed-template declarative CRUD, bounded import and export |
| Customer candidate | authority-engine/orqevia_backend/workspace/validation.py and workspace models/routes | Matching fixed-template semantics, owner-scoped persistence, revision and restore |

The canonical owner scaffold endpoint is not a public customer endpoint. Do not forward owner credentials, repurpose the owner session as a customer identity or make customer persistence depend on the owner host. One coordinator remains authoritative for existing intelligence; deterministic customer CRUD is not a new intelligence coordinator.

## Source-level findings and release gates

P0 — Generated HTML from generate_project interpolates name and description directly in title/body. The workspace adapter accepts bounded strings, not HTML-escaped values. A customer-facing preview must treat returned content as untrusted, encode text in HTML context and independently test markup handling before exposure. Do not render generated HTML in the trusted owner/customer origin.

P0 — Generator validation checks declared types, but unknown fields are not generally rejected and Python bool is an int subclass. Project and infrastructure port values lack a strict range check in the underlying generator. Enforce exact schemas, bounded values and operation-specific limits at the integration boundary; test bool and out-of-range numbers.

P0 — Existing materialize writes per-file, supports an explicit overwrite argument, and does not provide atomic whole-artifact publication. A path resolution check is not sufficient for adversarial concurrent filesystem changes. Customer construction should stay in memory initially; any materialization must use a new isolated staging directory, validate every path and total size before writing, prohibit overwrites, and publish only after complete verification. The repair planner accepts an operator path and recursively lists files; never expose it as a customer-controlled path operation.

P0 — Generated Docker/HTTP skeletons are not customer execution isolation; generated project binds all interfaces. Verification generator deliberately emits assert True placeholders, which must not count as real acceptance tests. Artifact fingerprints establish integrity of file content, not correctness, permissions, safe execution or reproducibility (timestamps can differ).

P0 — JS/Python declarative formats have a visible interoperability gap: JS export emits schema orqevia.application.v1 with top-level spec and records, whereas candidate lifecycle export uses format orqevia-application-v1 with nested application. Explicitly qualify one interoperable format, legacy import compatibility, and cross-language validation parity. Do not declare source portability on the basis of two independent passing suites. Test Unicode length/whitespace, numeric/bool distinctions, duplicate IDs, invalid shapes, byte limits and record limits.

P1 — Data ownership: existing SQLite operational state and optional PostgreSQL observation/knowledge adapters (app/postgres_intelligence.py) are independent of the new customer database. Supabase PR #234 is an isolated alternative, not an existing production data migration. Do not consolidate unrelated databases merely to simplify branding. Qualify identity provider, row isolation, recovery, revision semantics and backups before choosing a single authoritative customer data path.

P1 — Generated-artifact lifecycle: distinguish declarative application records, source bundles, executable builds, deployment artifacts and signed receipts; each needs its own schema and evidence. Existing version history is qualified for bounded declarative data only, not generated source deployment rollback.

P1 — Reuse UIEF and independent test/evidence patterns, not generated placeholder tests. Existing 21 identities, 36 Fabric contracts and 43 named operations remain in the intelligence domain; choose only relevant authorized capabilities. No blanket agent activation or MCP permissions.

## Next acceptance sequence

1. Pin existing source contracts, establish reviewed import/export compatibility with cross-language fixtures.
2. Qualify hardened generation with synthetic in-memory inputs; no subprocess, live deployment, provider calls or real data.
3. Add a narrow provider-neutral customer adapter only after identity, operation and output boundaries are independently verified.
4. Demonstrate deterministic generation with intelligence offline; test optional qualified provider fail-closed behavior separately.
5. Review owner UI and customer UI on desktop/mobile, accessibility, error/empty states, version history, and real test evidence. No 10/10 assertion without review.
6. Independently qualify execution and hosting, source and artifact provenance, restore and migration, cost and capacity before public release.

Selected direct relative-import and route declarations are recorded in selected-dependency-edges.json; this is not a resolved call graph, all dependency edges, or runtime verification. Physical CLI/MCP inventory remains pending. No changes to production, existing databases, model activation, host settings, or spending.
