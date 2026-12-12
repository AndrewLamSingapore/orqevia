# SQL–Python fabric maturity assessment — 2026-12-12

Source audit, not deployment acceptance. Preserve product data ownership, existing
authentication, secrets, models, and rollback evidence. No new runtime or provider.

| Repository | Observed implementation | Remaining integration gate |
| --- | --- | --- |
| ORQEVIA | SQLite event inbox, memory, projectors; optional PostgreSQL intelligence | Concurrent and crash-safe projection, durable retry, per-source authorization |
| THE PORTAL | PostgreSQL outbox, semantic retrieval and fallback | Real transport and end-to-end recovery with owning service |
| VELYQUA | Account-scoped SQLite and transactional outbox | Authenticated observation delivery and return receipts; observation only |
| Living Worlds | PostgreSQL and isolated RLS/recovery verification | Verify game-platform identity mapping and campaign isolation across relay |
| Sky Tablet | Python SQLite evidence registry and read-only API | Versioned public evidence adapter; no unsupported scientific claims |
| Maxwell Operations Toolkit | Deterministic Python estimator | Typed synthetic receipts; no actual commercial rates |
| Authority Engine | Portfolio event producer and public evidence relay | Verified read-only projection, freshness, source revision and provenance |
| VELYQUA Website | Presentation and local fictional exercise | Public product projections only, no duplicate database |
| AndrewLamSingapore | Canonical contract registry and qualification scripts | Versioned contract migration and generated validator parity |
| Lam Flask Portfolio | SQLite coursework and isolated recovery labs | Keep user/coursework data outside mesh; fictional receipts only |

All ten repositories contain the offline Neural Fabric peer; the 90-pair
research result is not SQL transport qualification. Existing event v1 permits
five logical sources, not ten repository names. Do not broaden the enum or
alias identities without an authenticated contract-owner migration.

## Findings from source inspection

- EventFabric._once checks projection status before the action, with receipt
  written afterwards in a separate transaction. Concurrent calls or a crash
  between memory write and receipt may duplicate episodes; MemoryStore generates
  random episode identifiers. Confirm using controlled concurrency and fault
  injection before changing production behavior.
- PortfolioRelayPoller acknowledges accepted inbox records even when projection
  fails. Decide and test durable local retry semantics versus withholding ACK;
  neither strategy is safe without idempotent effects and recovery.
- Graph projection upserts by subject identifier alone; qualify source-scoped
  identity, out-of-order events and explicit cross-source reconciliation.
- A shared event schema is validation, not proof of caller identity or permission.
  Require binding of producer principal to allowed event types and data scope.

## Qualification candidate

Run `python -m pytest -q tests/test_sql_python_fabric_qualification.py`.
Tests target 30 synthetic events, four projectors, sequential replay after
reopening, collision rejection, source rejection, pre-write failure retry,
integrity, and no automatic durable promotion. This does not exercise true
process crashes, concurrent projection, PostgreSQL transport or live systems.

## Promotion gates

1. Candidate CI and existing regression gates; no skipped mandatory checks.
2. Crash-safe, replay-safe per-projector effects and durable failure recovery.
3. Contract-owner review of logical producers, event families, versioning,
   provenance, and least-privilege identity binding.
4. Product-specific adapters and negative tenant-isolation tests.
5. Independently checked-out service integration with network faults, retry,
   restore, version mismatch, and separately scoped domain fixtures.
6. Authorized host acceptance, resource ceilings, rollback and independent
   domain accuracy. Do not force SQL storage into presentation repositories.

Evidence: app/event_fabric.py, app/memory.py, app/portfolio_relay.py,
contracts/portfolio-event-v1.schema.json, docs/GEOSPATIAL-VECTOR-VERIFICATION.md,
and the owning repositories' current source and dated CI evidence.


## Candidate implementation update

The candidate now uses deterministic portfolio episode UUIDs, canonical conflict
checks, and monotonic success receipts. Relay acknowledgement requires complete
projection. New inbox rows receive a recovery marker in the same transaction.
`EventFabric.recover_pending(limit=20, after_event_id="")` explicitly retries
marked incomplete events, at most 100 per call, and reports a continuation
cursor. No automatic scheduler or public recovery endpoint is introduced.
Unmarked historical rows are deliberately excluded from the recovery sweep:
old random episode identifiers require a separate read-only reconciliation.
This is not a guarantee of exactly-once graph effects or cross-database atomicity.

Qualification includes concurrent thread replay, an actual child-process exit
after the memory write, explicit recovery, bounded paging, and historical
exclusion. The existing MVE-001 workflow is enabled for this candidate to test
pinned VELYQUA, Portal and Authority Engine source fixtures against ORQEVIA.
All results require current-head CI evidence; synthetic fixtures do not prove
live service interoperability, production recovery or hardware acceptance.
