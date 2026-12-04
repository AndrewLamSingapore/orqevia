# ORQEVIA–Maxwell synthetic evidence interoperability

First bounded **source-level** integration demonstration. ORQEVIA hosts a standalone harness, not a live runtime dispatch or agent-authorization system. The scope is fixed to the public Maxwell educational estimator at commit `50a07f7d538092b3af882f88ac42c870de801756`, clean checkout required. It executes a single synthetic workload (700 cartons, one SKU, five workers, no special handling) and retains only worker-hour estimates, not pricing or customer data.

Python creates a versioned, domain-separated receipt containing the exact source revision, scope, classification and SHA-256 of canonical ASCII JSON array bytes. An ephemeral Ed25519 private key signs the fields and is never serialized. Node independently verifies the bytes, pinned scope, result and signature with a separately supplied demo public key, plus negative cases. The key is generated in the same isolated run: it is **not** external identity verification, trusted production signing authority, or proof of real-world authorization.

[Workflow history](https://github.com/AndrewLamSingapore/orqevia/actions/workflows/maxwell-synthetic-interop.yml). Run artifacts contain the synthetic artifact, receipt, public key and report only. Retention: 14 days. Verify each dated run before asserting success.

Next gates: reviewed runtime dispatch adapter, separate trust-root provisioning, revocation and replay policy, independent authorization evidence, and a separately tested public browser import. The existing Authority Engine fixed synthetic receipt is a different demo schema/key and does not yet verify this new receipt. No live systems, wallets, network actions, customer information, or financial authority are involved.
