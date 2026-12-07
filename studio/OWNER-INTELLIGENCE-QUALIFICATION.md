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
