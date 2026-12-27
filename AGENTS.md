# ORQEVIA engineering instructions

## Mission and current authority

Follow the [strategic mission](docs/STRATEGIC-MISSION.md), especially its
[guiding principles](docs/STRATEGIC-MISSION.md#guiding-principles) and
[qualification](docs/STRATEGIC-MISSION.md#qualification). ORQEVIA is the Human
Capability Accelerator and sole successor to JARVIS PRIME, which is retired.
Maximize accepted human outcomes and minimize human cost, rather than maximizing
agent activity, generated text or architectural complexity. Use the existing
[independent delivery reference mission #548](https://github.com/AndrewLamSingapore/orqevia/issues/548).

Start with [STATUS.md](STATUS.md) and
[ORQEVIA-CURRENT-STATE.md](ORQEVIA-CURRENT-STATE.md), including its
[source lifecycle boundaries](ORQEVIA-CURRENT-STATE.md#source-lifecycle-boundaries).
Resolve the latest canonical main commit and read
[operational manifest](governance/operational-manifest.json) and
[channel contract](governance/CHANNEL_CONTRACT.md) at that revision for recorded
architecture and observations, not proof of live state. Each working branch is
a candidate. Report the exact source revision; distinguish source, tests, CI,
merge, deployment, runtime and independent acceptance. Unchecked claims are
UNVERIFIED. Do not substitute past chat, memory, old branches or screenshots
for current evidence.

ORQEVIA owns shared orchestration and cross-product contracts. Each product owns
its code, configuration, contracts, domain data and releases. Reconcile claims
against the owning repository and observed deployment. Dell, ABEX and Lam share
operating authority under the [single-entity amendment](governance/SINGLE-ENTITY-AUTHORITY-AMENDMENT-20261016.md);
each acts only within actual authorized host access and credentials. Only Lam
may move items into Verified in STATUS.md. Do not fabricate receipts or
self-certify consequential outcomes.

## Architecture and useful execution

- Reuse one logical Core coordinator, direct capability handoffs and the
  independently recoverable service topology in [ARCHITECTURE_V1](docs/ARCHITECTURE_V1.md).
  New containers require demonstrated need; service consolidation requires
  measured benefit and explicit Owner approval. Do not create a monolith or
  containers for individual agent identities.
- Preserve all 21 registered identities and 29 owned responsibilities. Counts
  are inventory, not architectural quotas. Do not resurrect lead hierarchies,
  PRIME/SSOT, mandatory legacy 21-agent dependencies, DigitalOcean migration or
  Azure certification. Follow the [brand and naming boundary](governance/BRAND-AND-NAMING-BOUNDARY.md):
  retain signed evidence, pinned bytes and compatibility identifiers; never
  blanket-rename or delete historical records.
- Apply the [efficiency doctrine](docs/INTELLIGENT_EFFICIENCY_DOCTRINE.md),
  [model selection policy](docs/MODEL-SELECTION-POLICY.md) and
  [HOME_ECO runbook](docs/HOME-ECO-OPERATING-POLICY.md). Use deterministic operations
  where sufficient, otherwise the smallest comparably qualified intelligence.
  Independently govern Ollama and preserve the Windows knowledge dependency.
  No exclusive-provider, always-on or always-largest rule. Do not silently
  downgrade outcomes. Spread heavyweight benchmarks, regressions and live
  acceptance sequentially; protect resource headroom and responsiveness.
- Use the existing workflows, knowledge, memory, RAG V2/V3, FAISS, document and
  embedding paths before creating replacements. PIF and MEL must remain
  independently operable, disableable and reversible. No competing schedulers,
  unnecessary agents, governance systems, abstractions or disconnected demos.
  For master integration reuse the [architecture and acceptance rules](docs/TOTAL-INTEGRATION-ARCHITECTURE.md),
  item-level classification register and 20-test evidence matrix.
- Follow the [interface access standard](docs/INTERFACE-ACCESS-STANDARD.md):
  open ORQEVIA, enter the workspace, select a page, use the service. Restore
  valid trusted sessions in the background without ordinary re-enrollment.
  Preserve scoped HttpOnly credentials, revocation, backend authorization and
  privacy. Every navigation destination must function with loading, empty,
  offline, error and recovery states; no fabricated live data. Verify trusted
  refresh/restart, first-click Intelligence, direct God's Eye and sensitive
  operation denial when qualifying a deployment.

## Safety, scope and recovery

Preserve authorization, identity, TLS and certificate verification, security,
secrets, models, data, mission outputs, profiles, completed work and rollback.
The fail-closed Stable Spine, Action Harness, host guard, FAILSAFE and WASM
sandbox remain unchanged. Use HTTPS for new network integrations and live
acceptance; retire port 8081 permanently. Coordinate migrations of existing
private transports. Do not reintroduce the retired shared rate limit, deployment
queue guards, artificial queue delays, firewalls, mandatory execution sandboxes
or replacement approval ceremonies. Preserve existing narrow security and
resource controls. An explicit Owner background-admission pause persists until
explicit authorized resume; no restart, retry, completion, supervisor or
successor may clear it. Do not release unrelated producers during bounded tests.

ABEX private runtime work may resume only when online through authorized host
access; DELL remains parked. Follow the latest actual host checkpoint, not dated
pause or resume records. Never substitute DELL identity for ABEX or mutate a
sealed host baseline to manufacture current status. Linux and CLI/network work
are authorized within scope, as are bounded isolated qualification tests.
Do not initiate host mutation, production cutover, data migration, provider
activation, paid inference, spending, security relaxation or financial actions
without the required authority. Wallet audit is read-only. REA and MiroFish
remain excluded from installation, repair and integration; preserve audit
findings. The earlier rejected REA deletion must not be retried or bypassed.

Preserve the original [Owner missions](docs/owner-missions/2026-11-05/README.md),
[Git preservation closure](docs/forensics/20261015/GIT-PRESERVATION-CLOSURE.md),
[forensic scope](docs/forensics/20261015/CURRENT-FORENSIC-SUMMARY.md) and
[parked-work register](docs/forensics/20261015/PARKED-WORK.json).
Parked work remains parked without explicit reauthorization; parked does not
mean PASS. Save recovery checkpoints before deployment and after verification,
with exact revisions, unfinished tasks, process status, evidence hashes and
resume instructions. The original dated engineering instructions are preserved
in [Git history](https://github.com/AndrewLamSingapore/orqevia/blob/ac85c0e25be150bc7973752f896eca2b714058be/AGENTS.md);
do not use their superseded directives as current authority.

## Engineering workflow

1. Inspect the owning repository, declared contracts, current canonical revision,
   existing candidates and authorized scope. Reuse an existing relevant branch;
   use one consolidated branch/PR and one verified cutover per batch.
2. Define the measurable accepted outcome, baseline and risk. Implement the
   simplest robust, reversible change. Remove redundancy only after dependency,
   packaging, configuration, data, historical evidence and regression review.
3. Run relevant existing checks; add focused regressions for reproducible defects.
   Exercise failures, unseen inputs and recovery in proportion to risk. Measure
   useful outcomes, resource use and actual cost; preserve independent review.
4. Review the diff, check for regressions, dead configuration, stale claims and
   credentials. Preserve original evidence and failures; distinguish fixtures
   from real acceptance. Record each agent's objective, scope, resource/retry
   bounds and stop condition; prevent circular delegation.
5. Commit with evidence, push without force or history rewrite, and open or
   update the existing PR. Do not merge risky work automatically. Run required
   CI and follow owning release rules. Only deploy where authorized and verify
   actual runtime identity and outcomes. Update owning source before consumers
   and the existing resume mirror.
6. Report changes, revision, branch, PR, checks and localized blockers. Update
   STATUS.md for real status events only, never its Owner-reserved Verified
   classification. Do not imply an off-host test is a deployed result.

Proceed without repetitive routine approvals for authorized reversible work.
A BLOCKER must show present evidence that a specific operation cannot safely
continue. UNKNOWN is neither FAIL nor BLOCKER. Use PASS, FAIL, MONITOR,
DEFERRED, EXTERNAL, NOT APPLICABLE or justified localized BLOCKER. Continue
independent work despite a blocked lane. Ask Lam only for a real physical,
credential, financial, external-access or irreversible decision dependency.
Do not disable working tools, probes, agents, models or networking to make
status look clean. Independent review is useful and is not a blanket barrier
to reversible work.
