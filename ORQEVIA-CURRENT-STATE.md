# ORQEVIA source state - 6 November 2026

The current source uses direct capability handoffs, one logical ORQEVIA
coordinator and the existing service roles. The capability inventory preserves
the 21 existing identities and all 29 owned responsibilities without a lead or
reporting hierarchy. Tool selection grants no new execution or financial rights.

The supported application entrypoints are `app.production_entry:app` and
`app.interface_server:app`. The supported desktop and mobile interface is the shared HTTPS origin
at `/pwa/`; current origin, revision and device acceptance require host observation. The former standalone server and extra desktop/Pocket renderers are
retired. Their original bytes remain in `docs/history/` and Git history.

Read [the consolidated sweep](docs/ESTATE-SWEEP-20261106.md),
`system.manifest.json` and `deploy/product-runtime-v1.json` for current source
contracts. Source validation checks hashes, identity and ownership. It does not
certify agent competence, runtime health, hardware or an external deployment.

The ABEX host's actual state and private operational receipts live outside this
repository at `C:/Users/Admin/Documents/ABEX/ORQEVIA-CURRENT-STATE.md` and
`operations/resume-priority-20261106/`. Use its latest checkpoint, not dated
shutdown instructions. Current runtime revisions must be observed at the host.

Preserve user data, models, secrets, HTTPS, trusted sessions and rollback
evidence. Wallet investigation remains read-only. REA and MiroFish remain
excluded. Use one consolidated branch/PR and one verified cutover per batch.

## Source lifecycle boundaries

The supported source architecture is declared by [system.manifest.json](system.manifest.json), [runtime architecture](config/runtime-architecture.json) and [deployment contract](deploy/product-runtime-v1.json). The manifest is a source-integrity contract, not a complete dependency inventory or a live runtime receipt.

| Lifecycle | Meaning | Where to look |
| --- | --- | --- |
| Supported source | Existing direct dispatch, owned service roles and shared PWA entrypoints; actual deployed revision remains unverified here | Contracts above and [PWA guide](clients/pwa/README.md) |
| Qualification candidate | Optional experiments, proposed profiles, synthetic labs and branch work; not production authority | [STATUS](STATUS.md), [open PRs](https://github.com/AndrewLamSingapore/orqevia/pulls), [independent AI](docs/INDEPENDENT-AI-PROFILE.md), [gateway proposal](docs/CHINA-GATEWAY-READINESS-20261207.md), [Trust Fabric](docs/VERIFIABLE-AGENTIC-INTELLIGENCE.md), [GENESIS doctrine](docs/GENESIS-ARCHITECTURE.md) |
| Historical or parked | Dated designs, retired renderers, superseded instructions and previous handovers; not current blockers or automatic execution instructions | [October architecture](docs/TOTAL-INTEGRATION-ARCHITECTURE.md), [history](docs/history/), [parked-work register](docs/forensics/20261015/PARKED-WORK.json), [October forensic summary and checkpoint references](docs/forensics/20261015/CURRENT-FORENSIC-SUMMARY.md) |

Do not promote a candidate or revive a historical instruction on the strength of a file's presence. Keep forensic records, pinned bytes and recovery references intact. Remove duplicate navigation and superseded operational summaries; retire executable code only after import, packaging, configuration, test, compatibility and actual runtime dependency review. A source-only cleanup must not change credentials, storage, execution authority or live deployment.

## Owner identity retirement — 5 December 2026

ORQEVIA is the sole active system identity. The obsolete ChatGPT read-only connector was uninstalled; physical host cleanup remains unverified. See [legacy identity retirement](docs/LEGACY-IDENTITY-RETIREMENT-20261205.md). Preserve historical evidence and compatibility identifiers until independently reviewed.
