# Synthetic authenticated knowledge ingress candidate

This additive Python candidate reuses the existing Ed25519 Trust Fabric v1 receipt, trusted pins, grants, expiry, revocation and canonical wire verifier without modifying its signed fields or product allowlist. The request digest binds a canonical four-string array: knowledge request domain, source product, fixed recipient orqevia, and a 64-character lowercase hex nonce. The artifact digest remains covered by the existing signature. Admission checks the actual request digest and source against the verified receipt.

A caller-provisioned dedicated SQLite ledger atomically records source/recipient/nonce, rejects replay across connections and process reopen, and fails closed when unavailable or full. The 10,000-entry fixture cap intentionally has no automatic eviction. Verification itself is non-consuming. ACCEPTED means synthetic receipt admission only; there is no knowledge-store write, factual truth assertion, agent authority, production activation, or network call.

The legacy allowlist is unchanged; Sky Tablet is not admitted. A separately reviewed versioned policy and cross-language qualification are required before extending the product set. Genesis retains its original scope. Production still requires independently provisioned identity and policy, key custody, policy freshness, transport framing, durable ledger lifecycle and backup/recovery qualification, transactional coupling to any knowledge-store write, and live cross-domain acceptance tests.

The existing Trust Fabric workflow runs new synthetic admission tests alongside legacy vectors. Fresh exact-head CI is required. No test results or runtime capabilities are claimed before that qualification.
