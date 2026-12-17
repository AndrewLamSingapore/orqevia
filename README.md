[![ORQEVIA — Coordinate work. Preserve the evidence.](docs/repository-banner.svg)](https://authority-engine-app.vercel.app/orqevia)

# ORQEVIA · 奥启维亚

**Intelligence that acts. Results you can verify.**

> 简体中文：[README.zh-CN.md](README.zh-CN.md)

## First-time visitor

**Beyond agentic AI: building an interconnected intelligence ecosystem.**

ORQEVIA is a Python framework and authenticated workspace designed to turn a human objective into an accountable result. It coordinates AI models, authorised tools and independent applications, with evidence of the work. Model Context Protocol (MCP) provides a standard way to connect AI to tools and resources; command-line interfaces (CLI) support explicit engineering tasks. Neither grants authority by itself. The existing F09 tool contract and bounded MCP qualification are distinct from general production MCP connectivity.

The architecture identifies ORQEVIA Core, 21 registered agent identities, 36 Fabric contracts, Academy, Library, God’s Eye, Trust Fabric, DOT and ORQEVIA Studio. Results as a Service (RaaS) is the proposed commercial direction: agree on the outcome and acceptance criteria, verify delivery, and charge for accepted outcomes rather than model calls. Commercial operation is not established.

[Strategic mission](docs/STRATEGIC-MISSION.md) · [MCP and CLI qualification](docs/audits/2026-12-10/CLI-MCP-QUALIFICATION.md).

ORQEVIA helps coordinate authorised work and inspect the evidence behind a result. Start with the public walkthrough to plan a task, review a decision or create a local sample application; developers can run the Python execution lab without API keys. Private execution requires authorised access.

[See the public walkthrough](https://authority-engine-app.vercel.app/orqevia) · [Try the local execution lab](#independent-local-execution-laboratory) · [Architecture](docs/TOTAL-INTEGRATION-ARCHITECTURE.md)

**What is established:** The public walkthrough is illustrative; the local synthetic lab is independently runnable. Private execution requires authorization; independent cloud acceptance is not established.

## The Greater Vision

ORQEVIA's ambition is to move artificial intelligence beyond isolated applications into an interconnected ecosystem capable of reasoning, acting, remembering, collaborating and verifying outcomes.

**Beyond conversation.  
Beyond isolated agents.  
Towards interconnected, accountable intelligence.**

## See MCP execution in action

An independently runnable, isolated test connects an MCP client to ORQEVIA and calculates a real result with an inspectable receipt.

**Example:** Plan batches for 800 units, with 70 units per batch. The MCP tool returns **12 batches and 40 unused capacity units**. The client validates the receipt, rejects an altered receipt, and confirms that invalid inputs and unknown tools are denied. This passed using both tested protocol modes and loopback HTTP.

A second test sends a bounded text objective through real MCP stdio to the canonical guarded mission interface. ORQEVIA creates one deterministic SHA-256 mission and artifact, using zero model calls. The verifier checks the artifact digest and independently computes the expected result. A repeated request after MCP subprocess restart returns the same task; changed requests, foreign access and revoked credentials are denied.

[Inspect the passing CI run (17 December 2026)](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50049406100) · [Reproduce the isolated probes](docs/audits/2026-12-10/CLI-MCP-QUALIFICATION.md) · [Canonical mission source](docs/audits/2026-12-10/qualify_mcp_mission.py).

These are off-host, disposable tests, not a publicly hosted MCP service. The batch receipt is unsigned and PARTIAL; authenticated production transport, physical-host operation and commercial acceptance remain separate.

### Local intelligence, useful tools and recoverable missions

[Current source state](ORQEVIA-CURRENT-STATE.md) ·
[Issues](https://github.com/AndrewLamSingapore/orqevia/issues) ·
[Discussions](https://github.com/AndrewLamSingapore/orqevia/discussions) ·
[Wiki](https://github.com/AndrewLamSingapore/orqevia/wiki) ·
[Contact](https://authority-engine-app.vercel.app/contact?source=orqevia&intent=collaboration)

![MIT license](https://img.shields.io/badge/license-MIT-2E8B57?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square)
![PWA](https://img.shields.io/badge/interface-installable_PWA-0A7E8C?style=flat-square)

The public walkthrough is open. The owner workspace is protected by Cloudflare
Access, TLS and server-side session authorization.

## Verifiable agentic intelligence — AI × Web3

[Trust Fabric proposal, evidence register and release gates](docs/VERIFIABLE-AGENTIC-INTELLIGENCE.md) · [Portable action envelope source](app/evidence_product.py) · [Ed25519 verifier source](app/agent_cert_ed25519.py) · [Read-only Ethereum evidence lab](https://github.com/AndrewLamSingapore/the-portal/blob/main/lib/ethereum-evidence.js)

Existing source components are inspectable; cross-repository interoperability, current runtime signing and blockchain anchoring remain unverified or proposed. No wallet authority is granted. JARVIS PRIME is retired.

## China-native gateway direction · 中国自主智能网关

[Gateway charter and readiness register — 7 December 2026](docs/CHINA-GATEWAY-READINESS-20261207.md). Proposed evolution of the existing workspace into a separately isolated enterprise gateway for Chinese model integration, deterministic workflows and verifiable evidence. This is a qualification programme, not a public commercial API, mainland deployment or production-readiness claim. Existing owner access, offline precedence, domain ownership and release gates remain unchanged.

## Independent AI candidate · 自主人工智能

The opt-in independent AI profile (`ORQEVIA_INDEPENDENT_AI=1`) forces the existing local-only policy even if a legacy configuration attempts to enable cloud inference. Configure every model role explicitly with reviewed local weights and an exact JSON allowlist. Cloud adapters reject requests before resolving credentials. No American or other hosted AI service is required for the scoped offline execution laboratory. Model name checks do not establish weight provenance; actual isolation, digest, license, quality and capacity qualification remain required. See [independent AI profile](docs/INDEPENDENT-AI-PROFILE.md). No live configuration is changed. An explicit China cloud candidate permits the existing qualified direct DeepSeek route with disclosure and cost authorization, while offline mode takes precedence. Other Chinese cloud adapters require separate qualification.

## Local-only inference migration profile

Set `ORQEVIA_LOCAL_ONLY=1` in an isolated candidate installation to block cloud provider selection, cloud queue execution, direct external inference and HF QA. Existing local Ollama inference remains governed by capacity and authorization checks. Use only the loopback or Compose Ollama endpoint at port 11434 and reviewed locally installed model weights. This is a migration profile, not removal of legacy code from every installation. Configure Ollama cloud features off and enforce OS/container egress restrictions; a hostname check alone is not network isolation. Do not change live hardware settings or replace models before measuring memory, thermal and quality limits. Existing integrations outside inference require separate review. Test with `python -m unittest discover -s tests -p test_local_inference_policy.py -v`.

## Independent local execution laboratory

Run from a disposable checkout using Python 3.12 (standard library only; no API keys or model weights required):

```sh
python -m scripts.public_execution_lab --quantity 800 --units 70
python -m scripts.public_execution_lab --serve
python -m unittest discover -s tests -p test_public_execution_lab.py -v
```

Open `http://127.0.0.1:8765/` for the optional local browser interface. It runs a bounded synthetic batch calculation, invokes the actual portable evidence SDK in a new temporary SQLite ledger, checks the receipt and chain, and rejects an altered receipt. The calculation is local and the receipt is unsigned, with PARTIAL verification. No private workspace, host tasks, production records or trusted signer are accessed. The loopback server is not a public deployment and must not be exposed to the network. The demonstration proves only the scoped local calculation and integrity checks, not independent operation of all ORQEVIA capabilities.

## Public verification pathway

[Portfolio public Trust Centre](https://authority-engine-app.vercel.app/about#trust) · [Dated public browser audit history](https://github.com/AndrewLamSingapore/authority-engine/actions/workflows/live-public-browser-evidence.yml) · [Ecosystem evidence profile](https://github.com/AndrewLamSingapore).

Authority Engine's [browser audit pipeline (PR #181)](https://github.com/AndrewLamSingapore/authority-engine/pull/181) tests its own public surface, not ORQEVIA's authenticated runtime. ORQEVIA source, CI and deployment need separate verification.

## How it works — public engine and evidence

**Decision/data flow:** Task envelope → authority and scope checks → capability selection → execution → verification and artifact receipt → durable decision history.

**Inspect the implementation:** [System architecture](docs/TOTAL-INTEGRATION-ARCHITECTURE.md), [current source state](ORQEVIA-CURRENT-STATE.md), [status pointer](STATUS.md), [PWA](clients/pwa/README.md).

[Public CI history](https://github.com/AndrewLamSingapore/orqevia/actions) · [Historical reviewed source revision](https://github.com/AndrewLamSingapore/orqevia/tree/2bebfe715e89918ea6bc83061fbebb6b695a7998). Source, CI, deployment and independent outcomes are distinct. Public algorithms and tests are inspectable; private records, secrets and protected runtime contents remain protected. AI-assisted development is not a claim of unaided authorship.

## Current execution model - 6 November 2026

Read [the current source state](ORQEVIA-CURRENT-STATE.md) and [the consolidated estate sweep](docs/ESTATE-SWEEP-20261106.md). The native capability inventory has no lead/reporting authority; desktop and mobile share one HTTPS workspace. Parked useful engineering is consolidated with the dependency updates. Historical data, trust boundaries and recovery evidence are retained. Source facts and actual deployment verification remain separate.

### Direct execution foundations

Ordinary authorized objectives use direct task dispatch, task-qualified models,
shared knowledge and recoverable execution records. Capability identities are
an inventory, not a required management hierarchy. Scoped authentication,
secrets, consequential-action permissions and resource capacity remain technical
boundaries. The source release check verifies component hashes and capability
identity; historical portfolio manifests and generated checkpoints do not grant
runtime authority or gate the current release.

The live ABEX handoff is the workspace-root `ORQEVIA-CURRENT-STATE.md`; deployment receipts establish what is running.

## Start here

| You want to… | Go to |
| --- | --- |
| Explore the product | [Public walkthrough](https://authority-engine-app.vercel.app/orqevia); the operational workspace requires authenticated access |
| Understand the source | [System map](#system-map), [architecture](docs/TOTAL-INTEGRATION-ARCHITECTURE.md) and [PWA guide](clients/pwa/README.md) |
| Inspect evidence | [Source state and status pointers](STATUS.md) and [local verification](#local-verification); source and CI do not establish current deployment |

[Browse the project and source directory](https://github.com/AndrewLamSingapore/AndrewLamSingapore#selected-work) · [About Andrew](https://authority-engine-app.vercel.app/about)

## What makes it different

Task results, runtime identity, artifacts, permissions and deployment state are recorded separately. Sensitive actions fail closed; model contributions are distinguished from deterministic calculations and cited sources. Persistent storage retains decision memory, notebooks, task history and artifacts. The desktop and PWA expose loading, offline, failure, recovery and access states.

## Core capabilities

| Area | What it provides |
| --- | --- |
| Orchestration | Task decomposition, bounded handoffs, retries and terminal outcomes |
| Evidence | Execution receipts, artifact hashes, provenance and runtime binding |
| Memory | Durable decisions, searchable agent notebooks and scoped project/organization records |
| Intelligence | Operations telemetry, geospatial observations, source-grounded retrieval and cited evidence |
| Security | Owner/member isolation, credential protection, spending boundaries and recovery |
| Interfaces | Authenticated PWA, mobile-safe layouts and service-backed operational views |

## System map

```text
Owner / trusted device
        |
   TLS + Access + session authorization
        |
   ORQEVIA PWA / interface
        |
   objective and workflow orchestration
        |
   bounded agent roles + evidence ledger + durable memory
        |
   local models / compatible cloud providers / approved tools
        |
   results, receipts, artifacts and rollback state
```

## Public ecosystem

**Unified ecosystem register (9 December 2026):** [machine-readable public source baseline](docs/evidence/ecosystem-publication-baseline-20261209.json) records all ten connected public repositories at observed main revisions. ORQEVIA is the control plane; each domain retains its independent source, data, runtime and release authority. The register is a publication/discovery inventory, not a deployment receipt, an active adapter registry, or permission to execute. Public URLs are documented by the owning projects, not independently live-verified in this register.

Additional public pathways: [Founder profile](https://github.com/AndrewLamSingapore) · [Maxwell operations toolkit](https://github.com/AndrewLamSingapore/maxwell-operations-toolkit) · [Flask engineering portfolio](https://github.com/AndrewLamSingapore/lam-flask-portfolio). Coursework remains evidence only; no guestbook data or private records are integrated.

- [Authority Engine](https://authority-engine-app.vercel.app/) — public
  operations-intelligence portfolio and evidence hub.
- [VELYQUA product website](https://velyqua-website.vercel.app/) and [application](https://velyqua.vercel.app/) — software-first living-water intelligence with clearly labelled research goals.
- [The Portal](https://the-portal-ten.vercel.app/) — guided solo discovery, collective discussion rooms and an open intelligence Observatory.
- [Living Worlds](https://living-worlds-andrew-lam-singapore.vercel.app/) — governed,
  persistent world simulation.
- [The Sky Tablet](https://sky-tablet.vercel.app/) — Mesopotamian astronomy and
  cuneiform experience.

## Trust and evidence

`STATUS.md` points to [the current source state](ORQEVIA-CURRENT-STATE.md). Earlier portfolio status records are preserved as history. The
[operational manifest](https://github.com/AndrewLamSingapore/orqevia/blob/main/governance/operational-manifest.json) and
[channel contract](governance/CHANNEL_CONTRACT.md) are dated component and reading references; neither selects current architecture nor substitutes for an observed runtime receipt.
Historical, synthetic and live evidence remain explicitly separated.

Credentials, production data and provider entitlements stay external to source
control. Deployment, rollback and access controls are intentionally preserved.
The standing [fast-model policy](docs/FAST-MODEL-POLICY.md) prohibits slow local
models and keeps reasoning at maximum.

## Course and infrastructure qualification

[Current CSD engineering acceptance register](labs/csd/infrastructure/CONSOLIDATED-ACCEPTANCE.md) · [Reproduction guide](labs/csd/infrastructure/README.md) · [Course module mapping](docs/CSD-GATEWAY-QUALIFICATION-20261208.md). Distinguish successful disposable laboratory execution from actual cloud deployment, current production readiness and independent learner assessment.

## Local verification

```powershell
python scripts/validate_canonical.py
python scripts/check_canonical_state.py
python scripts/run_canonical_ci.py
```

Use an isolated `ORQEVIA_DATA_DIR` and `ORQEVIA_COMPUTE_QUEUE_DB`. PWA checks are
documented in [clients/pwa/README.md](clients/pwa/README.md).

## License

MIT. See [LICENSE](LICENSE).

## Cinematic experience standard

[Shared design standard](https://github.com/AndrewLamSingapore/authority-engine/blob/main/docs/CINEMATIC-STANDARD.md) · [Showcase source](https://github.com/AndrewLamSingapore/authority-engine/blob/main/src/pages/CinematicShowcase.jsx).

<!-- portfolio-cinematic-alignment-20261202 -->
## The wider journey — from experience to possibility

ORQEVIA is the active orchestration project. JARVIS PRIME is retired and historical only.

[Follow the cinematic journey](https://authority-engine-app.vercel.app/cinematic) · [Inspect operating evidence](https://authority-engine-app.vercel.app/evidence) · [Explore the complete GitHub portfolio](https://github.com/AndrewLamSingapore) · [Connect on LinkedIn](https://www.linkedin.com/in/lam-teck-sing-andrew-79886719/)

These portfolio links do not establish private integration, commercial availability or deployment acceptance.
<!-- /portfolio-cinematic-alignment-20261202 -->

## Independent portable evidence laboratory

[Build and verify the standalone Python evidence laboratory](docs/PORTABLE-EXECUTION-LAB.md). The original SDK and disposable calculation can be packaged together without the private runtime. Qualification and machine installation are separate.

## Technical interview and independent reproduction

[Technical assessment, reproduction exercise and reviewer criteria](TECHNICAL_ASSESSMENT.md). Independent execution and interview results are not yet certified.
