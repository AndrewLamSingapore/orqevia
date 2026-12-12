# Unified cognitive fabric — Phase 1 candidate
2026-12-10 | Source qualification only; not a deployed neuro-symbolic system.

## Design
Python is the implementation language for the cognitive core, symbolic rules,
model adapters, domain adapters, evidence verification, orchestration and test
automation. Preserve existing product interfaces and domain implementations;
do not impose a frontend rewrite or replace proven deterministic logic.
Use the existing ORQEVIA coordinator, not another control plane. Domain owners
retain data, rules, authorization and deployment. Shared reasoning is advisory.
Offline policy, cost controls, private workspace boundaries and rollback remain
unchanged. This extends the existing unified architecture, Trust Fabric and
China-native gateway charter without superseding their release gates.

## Portfolio register
All adapters below are proposals. README inventory reviewed 2026-12-10.

| Repository | Candidate responsibility |
| --- | --- |
| orqevia | Python cognitive core and evidence reconciliation |
| maxwell-operations-toolkit | First synthetic deterministic Python adapter |
| velyqua | Read-only synthetic observations; no equipment authority |
| the-portal | Hypotheses and provenance; preserve local discovery |
| sky-tablet | Read-only source and claim review |
| living-worlds | Advisory simulation; preserve deterministic game authority |
| authority-engine | Reviewed public evidence catalogue |
| velyqua-website | Reviewed product evidence presentation |
| AndrewLamSingapore | Public directory |
| lam-flask-portfolio | Preserve coursework; no guestbook integration |

## First fixture
scripts/cognitive_fabric_lab.py reuses the local execution lab and evidence
SDK; it independently checks integer capacity constraints and challenges a
synthetic proposal. No model is called, no cross-repository adapter is invoked,
no network or runtime route is enabled. No execution rights are created.
Receipt integrity is distinct from truth, authorization and model competence.

Run under Python 3.12 in a disposable checkout:
```sh
python -m unittest discover -s tests -p test_cognitive_fabric_lab.py -v
python -m unittest discover -s tests -p test_public_execution_lab.py -v
```

## Promotion gates
1. Pin source revisions and pass baseline regression tests; verify recovery.
2. Qualify the symbolic fixture and negative cases; review receipt integrity.
3. Add a Python adapter to a pinned Maxwell synthetic calculation; compare with
   the owning implementation. No live pricing or customer records.
4. Compare approved neural model proposals with deterministic baselines using
   blinded holdout cases, calibration, abstention, latency and resource budgets.
5. Publish versioned request/result contracts with strict schemas, provenance,
   authentication, scope, expiry, replay controls and independent verification.
6. Qualify each opt-in domain adapter separately; preserve offline operation.
7. Obtain independent runtime, security, recovery and resource acceptance before
   any production rollout. No cloud migration or public API is authorized here.

Record source, test, integration, deployment and operational verification
separately. Missing evidence remains UNKNOWN or BLOCKED, never PASS.
