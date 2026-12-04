# ORQEVIA Trust Fabric — proposed roadmap
**Public design proposal · 2026-12-04 · not a deployment or certification claim**

## Thesis
AI that reasons. Agents that act. Evidence that can be independently verified.
ORQEVIA is the current orchestration system; JARVIS PRIME is retired. AI–Web3 convergence here means selective cryptographic verification, not token issuance or autonomous financial authority.

## Public evidence register
| Capability | Current evidence | Limit |
| --- | --- | --- |
| Portable action envelopes, SHA-256, evidence ledger | [Source](../app/evidence_product.py) | Internal integrity is not external truth |
| Ed25519 certification verification | [Source](../app/agent_cert_ed25519.py) | Key provisioning, rotation and live use not established by inspection |
| Ethereum Sepolia read-only verification | [THE PORTAL source](https://github.com/AndrewLamSingapore/the-portal/blob/main/lib/ethereum-evidence.js) | No new transaction, wallet or anchoring demonstrated |
| Historical W3-01 design | [Parked design](https://github.com/AndrewLamSingapore/authority-engine/blob/main/recovered-designs/W3-01-RECOVERED-DESIGN.md) | Do not execute; original implementation/tests/receipts unknown |
| Runtime wallet audit | [5 November report](evidence/transformation-20261105/WALLET-REALITY-REPORT.md) | Dated, scoped finding; provider billing exposure separate |
| Current authority and source scope | [Current state](../ORQEVIA-CURRENT-STATE.md) | Host runtime requires fresh observation |

## Proposed interoperability contract
Versioned receipt carries schema version, public action identifier, issuer/key ID, authority scope reference, source revision, UTC timestamp, artifact SHA-256, evidence classification, verification result and signature metadata. Use a precisely specified interoperable canonical encoding and domain separation; reject duplicate keys, invalid encodings, unsupported versions and nonfinite numbers. Never redefine existing signature domains in place. Validate schema, digest, signature, key trust, validity/revocation, and provenance separately. Return VALID, INVALID, UNKNOWN or NOT_APPLICABLE with reasons. A valid signature establishes integrity and issuer binding under a trusted key, not correctness, authorization or external truth by itself.

Publish synthetic test vectors and negative cases: tampered bytes, wrong issuer, expired/revoked key, replay, unsupported schema, Unicode and number canonicalization, missing evidence. Separate public receipts from private artifacts; no unsalted digest of low-entropy private records. Do not expose secrets, host configuration or operational authority. Use explicit allowlists and redaction review. Blockchain anchoring, if ever approved, must be optional, aggregate synthetic evidence first, and avoid personal or sensitive data.

## Synthetic interoperability reference — candidate
A fixed synthetic Ed25519/SHA-256 test vector and independent Python verifier are provided in [tests/test_public_trust_vector.py](../tests/test_public_trust_vector.py). The matching JavaScript verifier and browser lab are reviewed in [Authority Engine PR #180](https://github.com/AndrewLamSingapore/authority-engine/pull/180). Both use the same restricted six-field JSON array and pinned demonstration public key. Reproduce the Python checks with `python -m pytest tests/test_public_trust_vector.py`. Check each owning CI result before promoting the evidence status. This is not live agent signing, key lifecycle management, production interoperability, or blockchain anchoring. No private key is included and no execution rights change.

## Portfolio integration
| Repository | Proposed responsibility |
| --- | --- |
| ORQEVIA | Canonical receipt contract, signer isolation, governed execution |
| Authority Engine | Public evidence catalogue and independent verifier |
| THE PORTAL | Read-only chain research and discovery provenance |
| VELYQUA | Observation/device/calibration provenance; no sensor accuracy claim |
| Sky Tablet / Project Genesis | Versioned claims, sources, scientific evidence |
| Living Worlds | Persistent state and achievement integrity; no NFT requirement |
| Maxwell Operations Toolkit | Reproducible calculation receipts; learning scope |
| VELYQUA Website | Explain verified capability and limitations |
| GitHub profile | Cross-repository navigation and evidence status |
| Flask Portfolio | Retain coursework scope; no blockchain dependency |

## Release gates
1. P0 — Specify schema, threat model, canonical encoding and public/private data boundary; review identity and current runtime independently.
2. P0 — Implement interoperable Python/JavaScript vectors and isolated signing/verification; fail closed on malformed or untrusted data.
3. P1 — Demonstrate synthetic end-to-end receipt, independently reproduce verification, and publish failure examples and CI evidence.
4. P1 — Extend per-project adapters only after tests; publish source revision, CI run, deployment receipt and independently observed outcome as separate facts.
5. P2 — Evaluate optional read-only blockchain anchoring only after explicit authority and privacy review. Current wallet investigation remains read-only. No funding, transaction signing, mainnet wallets, tokens, or automatic financial execution.

## Public claim rule
Use SOURCE-INSPECTABLE, TESTED (linked reproducible results), DEPLOYMENT-OBSERVED (dated receipt), INDEPENDENTLY-VERIFIED (method and evidence), or PROPOSED/UNKNOWN. Never promote a claim without supporting evidence. Preserve historical materials with dates; publish correction and supersession links rather than silently changing history.

This document is architecture and acceptance criteria, not implementation, security certification, deployment or commercial outcome.
