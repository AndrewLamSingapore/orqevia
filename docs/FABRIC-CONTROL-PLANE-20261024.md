# Fabric control plane and supported workbench operations

This increment extends the existing ORQEVIA stack. It adds no model, database,
public inference endpoint, product dependency or permanent agent.

`GET /api/collective/v1/fabrics/registry` and the existing
`/interface/v1/collective/fabrics/registry` gateway expose 36 versioned contracts.
The backend uses the existing bound-owner authentication. The interface uses
its configured workspace access mode and server-held forwarding credentials.
Registry discovery does not grant permission to execute a tool. No fabric
execution endpoint accepts arbitrary commands.

The Operations page discovers the real registry, selects a fabric and operation,
shows its scope and schemas, and submits explicit JSON parameters. Discovery and
selection never start an operation. Each response includes its execution UUID,
source revision and hashes. A lost response is recovered through
`GET /interface/v1/collective/fabrics/executions/{uuid}`; the browser never retries
an ambiguous POST automatically. Session changes and offline transitions clear
private inputs and results.

An execution UUID also binds its operation contract version. A POST attempting
to reuse it after that version changes receives 409, preserving the original
receipt. Historical GET recovery still returns the original source, version,
result and hashes. A new operation requires a new UUID. Before recording a fresh
result as COMPLETED, the runtime checks its declared supported output-schema
vocabulary and size; malformed output becomes a sanitized failed receipt without
retaining the provider's invalid payload. This shape check is not independent
verification of the result's factual correctness.

Speech results expose explicit playback and download only after validating the
PCM16 WAV container and SHA-256. They do not autoplay. Image inspection and
measurement accept an optional PNG picker with a 512 KiB limit, signature
validation and original-byte preservation. These operations provide supported
measurements, not general image semantics or speech recognition.

Authenticated discovery also supports `?summary=1` for compact routing metadata
and `?fabric_id=f04` for one complete contract. The default response remains the
complete catalog. Unknown or duplicated query parameters are rejected.

```mermaid
flowchart LR
    Owner[Owner session] --> Gateway[Existing HTTPS interface]
    Gateway --> Collective[Existing bound-owner collective API]
    Collective --> Catalog[36 versioned contracts / 43 named operations]
    Collective --> Execute[Bounded execution adapters]
    Execute --> Journal[Owner and tenant scoped execution journal]
    Execute --> Host[Existing inference / speech / browser services]
    Execute --> Source[Approved primary HTTPS sources]
    Collective --> Receipts[Local source-bound functional receipts]
    Engineer[Authorized local engineer] --> Runner[Repository check CLI]
    Runner --> Product[Selected owning repository]
    Runner --> Evidence[Unique execution directory]
    Evidence --> Rescan[Independent deterministic evidence rescan]
    Rescan --> Review[Review and existing release process]
```

Discovery reports implementations separately from current operational evidence.
Historical receipts remain recorded. Current VERIFIED requires a matching fabric,
version, runtime source, functional scope, named executed checks, receipt hash
and a validity window no longer than 24 hours. Readiness alone cannot pass.
Expired receipts become DEGRADED. Wrong-source, corrupted or missing evidence
remains unverified. An administrator can rewrite local files: this is not remote
attestation or an external tamper-proof anchor.

The optional evidence index is `$ORQEVIA_DATA_DIR/fabric-evidence/index.json`:

```json
{
  "schema": "orqevia.fabric-evidence.v1",
  "observations": [{
    "fabric_id": "f06",
    "version": "1.0.0",
    "runtime_revision": "<40-character deployed source revision>",
    "kind": "FUNCTIONAL",
    "scope": "SYNTHETIC_QUADRATIC_REFERENCE_ONLY",
    "observed_at": "<timezone-aware execution timestamp>",
    "expires_at": "<no more than 24 hours later>",
    "path": "execution.json",
    "sha256": "<SHA-256 of the original receipt>"
  }]
}
```

The referenced JSON must bind the same identity, source, scope and timestamps,
contain `status: PASS` or `FAIL`, and include a nonempty `checks` array of named
executed checks with individual PASS/FAIL statuses. Model assertions alone must
never be issued as functional execution receipts. Indexes are installed through
the existing administrator release process, not by a public reporting route.

The summary distinguishes fabric lifecycle counts from receipt-covered operation
counts. A passing receipt with an exact unique declared operation scope covers
that operation only. Operators can record additional operation coverage using
`operation` and exact declared `scope` on individual executed checks. Ambiguous
legacy scope descriptions remain scoped evidence without operation coverage.
A failed or expired receipt cannot contribute passing operation coverage.
The count is an administrator-controlled evidence declaration, not an independent
oracle, continuous service availability or qualification of broader fabric names.

Run a selected repository's existing checks:

```powershell
python scripts/evaluate_repository.py --repository C:/path/to/owning-repository --profile node --evidence-root C:/path/to/evidence
python scripts/evaluate_repository.py --verify C:/path/to/evidence/execution-id
```

Profiles are `python`, `node` and `static-web`. The local caller explicitly
authorizes execution of the selected repository's test code. Checks run
sequentially, have finite deadlines, stop on cancellation and bound saved logs.
The process inherits a small environment without provider credentials. This is
not a sandbox and does not promise to prevent trusted test code from reading its
own configuration files. No dependencies are installed by the runner.

Receipts retain intent, Git source and tracked content fingerprints before and
after execution, runner hash, exit codes, log hashes and optional JUnit evidence.
The verifier recounts executed test cases instead of trusting suite counters.
Failed exits, changed repository bytes, missing or changed artifacts, timeout,
cancellation and excessive output cannot pass. A dirty repository may receive
diagnostic results but is never release eligible. A passed test receipt does not
authorize publication, independently review AI output or prove a deployment.

ORQEVIA, Game Platform and Sky Tablet retain separate repositories, databases
and deployment lifecycles. This optional evaluation runner reads or executes
authorized tests in the owning repository without becoming a runtime dependency.

All 36 supported HTTP fabric contracts describe their actual request wrapper,
typed operation inputs and results, persisted execution receipt and response
envelope. The catalog contains 43 named operations. The separate F10/F12 local
operator contracts remain under `local_entrypoint_contract`. Definition and
schema validation do not change a fabric to VERIFIED; fresh functional evidence
for its stated scope is still required.

## Source qualification checkpoint — 17 December 2026

The following merged source changes passed their applicable CI workflows.
These are synthetic or bounded local test results, not newly observed
production functional receipts.

| Qualified boundary | Merged source | Evidence |
| --- | --- | --- |
| Shared atomic input/output contracts for 21 agents and 29 responsibilities; 177 synthetic task instances across valid, input-overflow and output-overflow scenarios | `dc0c27814f250206c2f6424aac1b9d6ad7613b20` | [PR 928](https://github.com/AndrewLamSingapore/orqevia/pull/928), [CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/49957550340) |
| Additional declared input constraints (constants, enums, object size and typed dynamic properties) before fabric admission | `1638e219206f16ed2820a617666fcf1a275a61d0` | [PR 929](https://github.com/AndrewLamSingapore/orqevia/pull/929), [CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/49956351249) |
| Existing 19-operation analytical, foundation and multimodal adapter matrix strengthened with invocation-count, replay and scoped receipt checks | `4215537bf55fa6db2b30405742563f59b054bd06` | [PR 931](https://github.com/AndrewLamSingapore/orqevia/pull/931), [CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/49959138576) |
| All 36 fabrics and 43 operations reject malformed top-level requests before journal admission | `b2d29581136d346d0571b019003898e4bc9c9a27` | [PR 930](https://github.com/AndrewLamSingapore/orqevia/pull/930), [CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/49959934667) |

The executable contracts and existing tests remain the authoritative inventories:
`tests/test_fabric_operation_admission.py`,
`tests/test_fabric_adapter_runtime_coverage.py` and
`tests/test_workflow_engine.py`. The admission matrix is not a claim that
every possible nested constraint is enforced, and the agent matrix uses
synthetic handlers, not model competence tests. Invocation-count checks
establish replay behavior for the tested execution identities, not universal
exactly-once external side effects. No CI result is installed into the
runtime evidence index or used to change fabric lifecycle state.

Current deployed service availability, functional receipts for the deployed
revision, independently assessed model quality, physical-device acceptance
and production release remain separate requirements.

F19 retains source-attributed local observations and adds primary-source HTTPS
retrieval. This operation accepts only the documented exact primary hosts,
validates every redirect, limits response size and excerpt length, rejects
credentials and nonstandard ports, and has a hard 20-second deadline. It records
the final URL, retrieval time, media type, byte count and content hash. A fetched
page or excerpt is source material, not a verified fact or an instruction to
execute. It performs no model invocation or paid generation.

The deployment qualification includes actual HTTPS request/result validation
against Draft 2020-12 schemas, independent numerical/content/hash oracles,
persisted readback, deliberate rejection checks and real browser interactions.
Keep failed receipts: contract mismatches discovered in staging must be corrected
and retested before promotion. Source tests, CI, staging and production receipts
remain separate records.

Existing financial scenario calculations and last-value forecast evaluation
are reused. Full forecasting, general multimodal understanding, physical
automation, confidential-computing hardware guarantees and broader fabric
roadmaps are not certified by these operation contracts.
