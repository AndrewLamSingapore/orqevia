# Portable Linux runtime — operator acceptance packet

Status: HOLD. This packet is a manual evidence checklist, not a launcher, a validated approval token, or permission to execute. It supplements [the cloud candidate contract](CLOUD-RUNTIME-CANDIDATE.md) and its existing qualification gates. Copy the [blank acceptance record](../deploy/portable-runtime-acceptance.template.json) to protected storage outside Git. Leave all unknown fields null; never populate approvals from synthetic evidence. Do not commit actual host identifiers, credentials, private request bodies or approval records.

## Gate A — authorization and inventory (no deployment)

- Owner records exact approved host/project, expiry, workload and budget, including hosting cost even when model-call cost is zero. No new billing, model download, cloud provider activation, or access to ABEX/DELL is implied.
- Select one dedicated Linux host, actual architecture, approved pre-existing local model weights and model licenses, exact tags and externally approved manifest/blob digests for each required fast/deep/evaluator/embedding role. Select reviewed immutable image references and actual architecture-specific image IDs; a tag or multi-platform index alone does not identify the loaded image.
- Record host capacity, storage headroom, model load and thermal limits, rollback ownership and a measured compute profile. No invented capacity or model selections. Keep owner data and credentials separate; no second production coordinator.
- Require a separately trusted observer with host and transport observation access. No Docker socket in an application container. Keep approval anchors outside the runtime writable scope.

## Gate B — read-only preflight (authorized host only)

Resolve the existing root Compose plus cloud overlay with a fresh private environment file and unique project. Use `config --quiet` and inspect resolved configuration privately; do not publish expanded environment variables. Verify exact source/image, locally available images, distinct external local volumes, loopback-only binds, disabled optional profiles, no production credentials, and explicit local-only model-init. Verify effective environment, including any host-shell overrides. Reject absent images rather than pull implicitly.

Verify the preexisting store with the offline verifier for every approved manifest and independently approved byte budget. Inventory other identity/configuration files and all potential writers separately. The verifier checks referenced bytes only, not the directory's complete identity or immutability. Do not start the runtime if any expected bytes, images, capacity, or independently approved identity is absent.

## Gate C — model-free candidate (separate recorded authorization)

Use the existing cloud candidate startup sequence with `--no-deps --no-build --pull never` for backend only. Explicitly qualify host-level egress restrictions before launch; loopback publishing and disabled provider variables do not prove egress isolation. Demonstrate permitted internal routes and denied external routes without contacting external services or exposing secrets. Reject unrelated background producers, automatic resume, or duplicate scheduler ownership. Verify authenticated health, deterministic work, model-unavailable denial, persistence and quiesced rollback to a separate volume. Record the actual runtime generation. Keep interface/tunnel/coaching and paid provider activation excluded.

## Gate D — one bounded real model experiment (new explicit admission)

Only after gates A–C and a separate reviewed admission, start the pinned pre-provisioned model runtime, no pulls, with effective read-only model path. Use existing model-check profile only to check approved tags; it is not model-byte proof. Verify actual process/socket ownership, effective loaded model path and bytes, writer exclusion, image ID, host boot ID, container/process generation and approved model digest using trusted host observations. A reported API version/tag is supporting evidence only. If startup requires relaxing storage protection, stop and return HOLD.

Use one approved non-sensitive workload on the existing non-shared queue. Record atomic job/attempt/provider/route/reservation and exact dispatched bytes, cancellation state, independent observation of actual request/response bytes and process binding, on a bounded observation window. Use the offline runtime-binding diagnostic only to compare trusted projections; it cannot authenticate them or grant execution. Hash actual observed response bytes, not a reserialized response. Recheck approved inventory and generation after execution. Record termination independently; a completion receipt is not backend-wide quiescence. Deny on any mismatch, timeout, revoked admission, generation change, concurrent writer, or uncertain termination.

## Gate E — acceptance and review

Retain private evidence references in the copied record. Exercise changed weights, wrong tag, stale attempt, provider mismatch, invalid scope, revoked admission, replacement/restart, and ambiguous endpoint controls without weakening live protections. Distinguish synthetic negative controls from actual-host negative controls. The independent reviewer must verify source, artifact provenance, actual model use and recovery; approval is separate from the record. Missing, stale or contradictory evidence means HOLD.

Only then consider a separate single-flight activation proposal. Compare equivalent authorized workloads with and without sharing, including independent evaluator isolation, cancellation, accuracy, actual physical call counts and resource cost. No savings claims based on coalesced reservations alone. Do not enable shared inference or collective learning from this packet.

## Existing evidence and limits

Reference candidate ffebf89ca410 passed 10/10 workflows; native AMD64 and ARM64 host/mount observations were synthetic and zero-model-call. The reconciled source candidate requires its own exact-head CI. Those archives and the offline diagnostic do not establish real Ollama startup, process-to-endpoint ownership or actual weight use. This packet does not provision a host, authorize billing or change runtime state.
