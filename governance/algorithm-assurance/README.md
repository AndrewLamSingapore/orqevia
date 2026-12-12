# ORQEVIA Algorithm Assurance Framework — v0.1 candidate

ORQEVIA coordinates assurance; each owning repository retains its own source, data, release and runtime authority. JARVIS PRIME is retired. This is an additive offline candidate, not a replacement for STATUS.md or any existing governance policy.

## Scope and limits

The registry is a partial seed of 19 algorithm-bearing components across ten public repositories, pinned to revisions observed on 2026-12-10. A component can contain several algorithms. All entries are A0/unverified. The validator checks structure, not file existence at remote revisions, current main drift, correctness, reviewer identity, deployment or real-world outcomes. No private host access, credentials, model calls, network actions or production authorization are introduced.

## Run

```sh
python -B scripts/algorithm_assurance.py
python -B -m unittest discover -s tests -p test_algorithm_assurance.py -v
python -B scripts/algorithm_assurance.py --require-qualified
```

The last command deliberately returns 1. CI checks the registry and tests the fail-closed behavior; it does not block all existing product releases. The qualification gate cannot promote any entry in this version.

## Qualification design (future increments, not implemented)

A0 discovered; A1 documented contract and owner; A2 correctness tests; A3 adversarial/property tests; A4 independent reproduction bound to exact commit and artifact hashes; A5 measured optimization with correctness parity; A6 separately approved production qualification; A7 monitored and requalified. Research-only components need proportionate gates, not automatic production promotion.

Independent evidence must identify the tested commit, source paths, test command, fixture hashes, result, environment and authenticated reviewer or verification service. Self-authored JSON or green CI alone is insufficient. Expired evidence, changed source, unresolved blocking findings or unverifiable reviewer identity must deny promotion. Separate audit, remediation, and approval responsibilities. Future gate integration must be explicitly reviewed per owning product.

## Remediation sequence

1. ORQEVIA evidence validation and governance boundaries.
2. VELYQUA decision safeguards and sync consistency.
3. The Portal evidence-verification consistency; historical paid model helpers remain retired.
4. Research numerical boundaries, replay integrity, operational calibration, and remaining product controls.
5. Complete the function-level inventory and add independent signed evidence verification before any certification claims.

Detailed defect reproduction remains in the separate audit work product; do not treat this public registry as a vulnerability report.
