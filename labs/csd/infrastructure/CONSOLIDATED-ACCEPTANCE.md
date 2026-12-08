# Consolidated CSD acceptance — 2026-12-08

Qualification remains isolated in stacked PRs #561, #562 and #563. No promotion is authorized by this record.

Verified evidence:
- Foundation canonical CI: https://github.com/AndrewLamSingapore/orqevia/actions/runs/48000843239
- Independent Studio container acceptance (separate synthetic staging candidate): https://github.com/AndrewLamSingapore/orqevia/actions/runs/48001706238
- Latest provider offline qualification: https://github.com/AndrewLamSingapore/orqevia/actions/runs/48007054731
- Latest restricted HTTP quota qualification: https://github.com/AndrewLamSingapore/orqevia/actions/runs/48007054706
- Latest observability privacy qualification: https://github.com/AndrewLamSingapore/orqevia/actions/runs/48007054725
- Infrastructure execution: https://github.com/AndrewLamSingapore/orqevia/actions/runs/48007054849 — Ansible two runs, each ok=6 changed=0 failed=0; Terraform mock plan 1 passed; kind Job completed and five Python tests passed. Network policy enforcement and real AWS provisioning were not tested.

The stacked PR now invokes the existing canonical reusable CI workflow without changing quality gates, to validate the cumulative revision before any consolidation. Full canonical acceptance at the new revision remains pending; targeted green jobs alone do not establish this.

Jenkins execution, actual Azure and AWS exercises, network enforcement, production ingress integration, persistent staging, provider live qualification and Vercel hosting remediation remain open. SilverCare SG is excluded. Do not equate CI evidence with learner assessment or production readiness.

## Integrated security consolidation

Independent security hardening at 36c584a253829b1d67f5b8e7d10aa2d5bbb52a2b passed all three CI jobs in run 48015155027 (authentication, tenant stores, credential lifecycle, actual-router PostgreSQL quotas and real loopback TLS ingress). The CSD baseline 4505ea27bc255c734e1d0bf05c89ecc2f32d91ae passed 26 GitHub checks including canonical CI, CodeQL and infrastructure qualification. Both were based on 80ee67263d342bb5c0f339233e2283194e2d4a06; their changed paths do not overlap. The integration commit combines the verified blobs from both histories without changing those implementations. New cumulative acceptance is required on the exact integration revision. Previous results do not establish integrated production readiness. Vercel remains rate limited; protected main, live infrastructure and owner data must remain unchanged until release requirements are satisfied. Record isolation uses separate private SQLite staging stores; scoped auth, quotas and record mode are opt-in, and tenant result delivery is disabled. No live provider traffic or persistent staging qualification is claimed. SilverCare SG remains independent.

## Independent gateway boundary

The consolidated revision c4f8d1c7c26885a96e383de8717640d376e7b493 passed all 32 GitHub checks and 17 workflows; the separate Vercel deployment status remains failure. The next candidate adds app.gateway_qualification:app, not mounted in the owner application or the retired Portal relay. Its two POST routes require opt-in qualification mode, a dedicated gateway scope with file-backed scoped identities, a bound tenant store, and enabled local-staging PostgreSQL admission. Shared credentials never gain the new scope. The calculate route performs the existing deterministic synthetic workload and validates actual unsigned evidence SDK receipts in a disposable ledger. The provider-plan route accepts only a provider identifier and explicit consent/classification for a fixed synthetic prompt; uses the existing catalog, China policy and reasoning-budget checks, with provisional 128-token output and USD 0.01 planning ceiling. Planning is not execution authorization or a budget reservation. There is no external provider call, owner ledger access, persistent receipt, public API or cloud spend. Tests use synthetic credentials, real policy and SDK, and mock quota admission/catalog; real database and TLS were verified separately for integration routers. Need dedicated live-network qualification, actual durable budget reservation, isolated execution ledger, provider evidence, secure staging configuration, credential synchronization, capacity, host access and explicit release gates before dispatch. Do not deploy publicly or reuse owner credentials. SilverCare SG remains independent.
