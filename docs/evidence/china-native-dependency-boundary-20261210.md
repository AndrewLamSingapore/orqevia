# China-native V1 — dependency and data-boundary qualification (CN1/CN2)
2026-12-10 · Source review, NOT deployment qualification · Tracking #597, #590 and the 2026-12-07 charter.

## Scope and observed source
Review of main: Dockerfile blob d7f9061b90c1876393aef161b8ce40d5bb31a925; docker-compose.yml blob 9e4231c948d806d01f3bd497314568b8871f8007; README.md blob 47afe9ea5e4854f8e38275ac799c204dc1139e7d; pyproject.toml blob aa509202182a124b9bd98b382803251a0d901b88. Compose review covered lines 1–290; inventory is deliberately partial. No resolved production configuration or runtime traffic was inspected. Defaults and optional integrations are not evidence of actual use.

| Dependency / source observation | Phase / candidate treatment | Qualification evidence required |
| --- | --- | --- |
| Dockerfile: python:3.12-slim, mutable base tag | Build: approved digest and domestic artifact registry or offline import | Per-arch digest, signature/provenance, SBOM, Debian advisory applicability and reproducible build |
| Dockerfile: explicit pypi.org security wheel index; normal pip installs for other requirements | Build: locally curated hash-verified wheelhouse, offline install; reviewed mirror only as acquisition path | All transitive hashes, wheel licences, platform compatibility, offline build with no external network |
| Dockerfile: vendored modified MBTI wheel | Build: retain only after source-to-wheel and licence review | Hash, upstream licence, modification record, reproducibility |
| Dockerfile: Azure verifier pin metadata | Verification: preserve historic verification; enterprise candidate uses separately qualified local trust roots | Key lifecycle, historical verification and revocation tests; no assumption of Azure runtime calls |
| README: Cloudflare Access owner boundary | Owner-only: preserve; enterprise boundary needs independent qualified identity/TLS | Separate issuer/audience and tenant authorization; mainland access test; recovery |
| Compose: Ollama and model-init, configurable image; Gemma default models | Runtime: use reviewed immutable local artifacts and candidate Chinese weights with explicit role mapping | Offline startup, weight provenance/licence, model performance and hardware acceptance; no automatic pull |
| Compose: Tavily/HF inputs, frontier/cloud GPU, Higgsfield, China cloud modes | Runtime: absent in first synthetic candidate; no credentials, no automatic fallback | Negative dispatch and network tests, zero-budget enforcement |
| Compose: Vercel portal default, Supabase public trace default, relay and probe settings | Runtime: exclude external relay, probes and public trace from enterprise process | No cross-boundary routes or secrets; DNS and traffic capture, negative integration tests |
| Compose: OTLP default loopback, optional telemetry | Runtime: disabled initially; later customer-controlled local telemetry | Payload minimization, endpoint identity, log/export controls |
| Compose: shared /data volume and owner-specific bind mounts | Runtime: new isolated state and service identity, no owner mounts | Tenant and role isolation, non-root permissions, backup/restore, destruction and rollback |
| Compose: positive default general and media cost ceilings | Runtime: enterprise synthetic profile must explicitly deny paid work | Existing #590/#592/#593 qualification, retries/concurrency and all provider routes |
| README: public Authority Engine Vercel walkthrough and GitHub | Discovery/development only; not a qualified mainland runtime dependency | Mainland access and publication parity; reviewed domestic source/artifact mirror with no private data |

Further inventory: remaining Compose profiles, source-wide outbound client call sites, browser assets/CDNs, CI/registry and package acquisition, DNS/TLS time sources, backups, administrative access and support. Resolve all inherited environment values without recording secrets. Source scans must be reconciled against actual network tests; absence from this table does not prove absence from runtime.

## First candidate boundary (design; not enforced today)
- Customer-controlled isolated execution, synthetic Maxwell workload, existing deterministic calculation and portable evidence SDK. No public ingress or connection to owner host, private records, provider credentials, paid inference or arbitrary tools.
- Separate deployment identity, ephemeral state and network namespace; process non-root, no capabilities, no privilege escalation, no Docker socket. Read-only filesystem except explicit disposable paths. Default deny outbound network, including DNS, IPv6 and proxy routes; loopback or isolated approved intra-service paths only. No downloads at runtime. Never treat a URL string check as an egress firewall.
- No shared owner auth token, database, signing keys, backups or configuration. Tenant identity derived from validated authentication, not request-supplied tenant identity. First synthetic candidate is single-tenant; do not claim multi-tenant support until isolation tests pass.
- Local-only and independent AI policies take precedence; zero cloud and media expenditure; no model calls needed for first demonstration. Verify every dispatch path independently.
- No publication of raw prompts, outputs, logs, credentials, machine identities or customer metadata; only reviewed synthetic aggregate evidence.

## Data-flow review register (proposed; all tests OPEN)
| Data class | Approved first candidate flow | Negative test / acceptance |
| --- | --- | --- |
| Authentication and tenant identity | Local verifier and isolated session; never owner issuer | Wrong issuer/audience, expired/revoked identity, tenant spoofing |
| Synthetic request and result | Local deterministic function only | Unknown action, malformed inputs, arbitrary URL/shell/tool and oversized payload denied |
| Audit receipt | Local dedicated ledger; no automatic export | Tampered receipt rejected; signer/unsigned status explicit; no secrets or raw sensitive content |
| Logs/metrics | Local minimized output only | Secret/prompt canary absent from logs and traffic; no remote exporter |
| State/backup | Dedicated disposable state; later approved mainland encrypted backup | Unauthorized reads denied; isolated restore and verified deletion |
| Support/administration | No external support channel in candidate | No inbound owner-host access; no remote telemetry or credentials |
| Provider prompts/outputs and billing | No provider dispatch | Missing consent, missing price, zero limit and retry races deny before network |

Actual personal information, role/controller allocation, lawful basis, retention schedule, data-subject rights, impact assessments, export mechanism and sector obligations require qualified review before a real pilot. Mainland China is distinct from Hong Kong and overseas processing regions. Default deny cross-border transfer; no claim that all cross-border transfers are legally prohibited.

## Candidate sequence and release hold
1. Keep #590 open. Existing recorded residual advisory matches require review, not suppression. No release approval based on source review.
2. Complete full dependency/data-flow register with exact revision, component owners and independent reviewer.
3. Prepare reviewed offline artifact bundle and verify native AMD64/ARM64 builds; attach SBOM, licences, digest and security evidence.
4. Exercise disposable enterprise boundary with existing Maxwell/evidence components; record test commands, negative results, packet/DNS evidence, restore and rollback; no customer data.
5. Only after G4 evidence and G5 business/regulatory eligibility, consider customer-controlled mainland staging. No procurement, production changes, provider calls or filings from this work.

CN1 and CN2 remain OPEN; this register is partial source evidence, not a pass. All remaining CN3–CN7 and G0–G7 gates retain their charter status. The existing owner workspace is unchanged.
