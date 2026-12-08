# Owner-only Studio intelligence qualification

The existing bounded synthetic inventory mission is an operator diagnostic, not a customer-facing service, release, agent certification or production attestation. Run from a reviewed ORQEVIA checkout on an authorized POSIX operator host, using a trusted HTTPS backend, the exact approved deployed runtime Git revision, and the existing pinned compiler Git object. Do not send credentials in chat, command arguments, repository files or logs.

Create a private journal directory and supply an operator-assigned unique mission UUID. Reuse the same UUID when checking an interrupted mission; never rerun it or generate a replacement ID simply to bypass an incomplete reservation. Reconcile the existing server queue and operator journal first.

```sh
mkdir -m 700 /path/to/private-studio-journal
python -m scripts.studio_inventory_mission \
  --origin "$ORQEVIA_HTTPS_ORIGIN" \
  --compiler-checkout /path/to/approved/checkout \
  --mission-id "$MISSION_UUID" \
  --expected-runtime-revision "$APPROVED_RUNTIME_REVISION" \
  --journal-dir /path/to/private-studio-journal
```

The owner token is entered interactively. The mission reserves its UUID atomically, fsyncs the directory and reservation before dispatch, checks the reported runtime revision through the existing A19 deterministic dispatch before and after the four inference stages, binds each observation to a fresh random challenge and the returned canonical ArtifactFactory metadata, and writes a redacted, hashed receipt. A crash or uncertain dispatch leaves the reservation intact. The local directory must be operator-owned and inaccessible to other users; do not use a shared or untrusted filesystem.

This is local cross-process replay prevention for the same journal and UUID only. It is not server-side idempotency across hosts or a cryptographically attested deployment identity; a runtime could change and return between observations. A successful receipt must still be independently joined to canonical action, artifact and worker records by the authorized runtime verifier. No live execution is implied by offline tests.

## Readiness and independent evidence handoff

Before dispatch, confirm the actual authorized operator host, read-only hardware and storage health, available storage, running service and local model identities, trusted TLS and exact deployed revision. Stop on unresolved data-integrity or hardware problems; do not restart services, replace models, migrate data or disable certificate checks to make this diagnostic pass. Run the pinned compiler and offline acceptance checks in a separate reviewed checkout; no production checkout replacement.

The redacted stage receipt retains the observed model and provider, actual cost, attempt count, creation/start/completion timestamps and request/result/schema hashes. The authorized verifier must reconcile these fields with existing worker, action and artifact records rather than accept the operator's receipt as independent proof. Keep raw prompts, model outputs, account credentials and private journals off public issue threads. Report only the bounded outcome, approved revision and appropriate redacted evidence references. Record missing verification as unknown, not passed. A successful bounded mission does not establish independent product installation, operational recovery or ecosystem-wide certification.
