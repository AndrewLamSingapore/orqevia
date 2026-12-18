# ORQEVIA advisory skills

[skills/manifest.json](skills/manifest.json) is the single registry for recorded skill classifications, versions, owners and dependencies. Individual packages are in `skills/<skill-id>/SKILL.md`. This document does not maintain a second classification table.

## Qualification evidence and limits

The registry records 13 advisory skills as qualified. [Commit 72412ee](https://github.com/AndrewLamSingapore/orqevia/commit/72412ee0005f675c81d9945cb5c1810d92cbbaec) records 64 locally passing skill, registry and fabric tests and the classification change. This is historical reported source evidence, not independent verification of current runtime competence or deployment.

The Hyper-Inference Fabric (`app/hyper_inference/`) was previously qualified by owner approval after PR #312 CI. Its engine and channel registries, mock proxies, evidence matrices and adaptive router remain advisory. See `tests/test_skills_registry.py`, `tests/test_advisory_skills.py`, `tests/test_hyper_inference.py` and `tests/test_hyper_inference_integration.py` for reproducible source checks. Registry assertions alone do not establish skill competence.

## Qualification workflow

1. Define interfaces, outputs and error contracts.
2. Implement and test deterministic, negative and security cases.
3. Preserve pass/fail receipts and record versions, hashes and ownership.
4. Gate A: interfaces, tests, security controls, error handling and evidence.
5. Gate B: integration compatibility, failure containment, recovery and no critical regression.

Both gates are required for qualification. Recorded classifications do not independently demonstrate that these gates remain satisfied.

## Activation and rollback

All skills remain `advisory_only`. They grant no tools, spending, release or execution authority. Activation requires a separate owner-approved change; consequential actions retain the independent approval paths in `app/routing_policy.py` and `app/host_guard.py`.

Manifest schema versions change only for breaking format changes. Preserve historical entries and prior package versions for rollback. See [current source state](ORQEVIA-CURRENT-STATE.md) for runtime evidence boundaries.
