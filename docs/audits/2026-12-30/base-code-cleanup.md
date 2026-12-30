# Base-code cleanup — 30 December 2026

Baseline: `1878b5cfcffd7fe5061f8ee6a21614ee03f37d34` on ORQEVIA `main`.
Scope: repository-wide static inventory and reference review, with focused
behavioral qualification. This is not deployment or independent host acceptance.

## Assessment

- Inventoried all 2,690 tree entries, including 2,299 files. Examined application
  imports, function bodies, packaging, configuration, tests, clients and reference
  material. Static analysis is not proof that every runtime path was exercised.
- Materialized and checked the Git blob identity of 2,263 text/source files.
  Seventeen historical log downloads did not match their recorded blob identity
  and were excluded. Nineteen large or binary assets were not needed for these
  source changes. No historical or binary material is removed by this change.
- Parsed all 295 application Python files. An apparent unused module,
  `app/local_document_extract.py`, is actually launched with `python -m` by
  `app/local_knowledge.py` and is part of the fabric dependency inventory.
- Found 11 groups of identical nontrivial files in the available snapshot:
  historical receipts/manifests and the documented/source application icon.
  Identical bytes alone do not justify deleting provenance or distribution copies.
- Reviewed the 17 existing open PRs. In particular, #1083 owns document revision
  and upload deduplication; #1116 owns request-local vector validation; #1117,
  #1118 and #1120 own isolated architecture qualification. Those changes are not
  imported, replaced or declared accepted by this cleanup.

## Implemented

Twelve certification reviewer modules now import the existing
`atomic_json.reject_duplicate_keys` under their existing private hook names.
The repeated dictionary-building loops are deleted. Domain-specific arithmetic,
field sets, type checks, response limits and public verdicts remain separate.
Duplicate-key rejection still applies after JSON escape decoding and at nested
object levels. Direct private hook exceptions now use the shared helper's
`duplicate JSON key` message; reviewer-facing verdicts remain unchanged.

The reviewers, including A17 cross-review, also convert parser `RecursionError`
into their existing strict-JSON rejection verdicts. Fault injection reproduces
the unhandled exception on the baseline. Deep valid JSON is rejected by the
field contract or by the parser, depending on the interpreter; this audit does
not claim that every interpreter exhausts recursion on the same payload.

Removed twelve unused imported names and one unused exception binding from ten
modules. The source diff removes 91 net lines before adding tests and this report.
The new 49-case regression file is included in the existing canonical CI runner.

An attempted lint suggestion in `hf_serverless.py` proved unsafe: its exception
binding is conditionally reassigned and later re-raised. A broader test run
caught the resulting failures. That file was restored completely; the final
affected-module rerun passed. Lint suggestions are not deletion authority.

## Validation

- Certification suite plus collector: **3,407 passed**.
- Other affected-module tests: **184 passed, 18 skipped** by existing conditions.
- Shared primitive, new JSON boundary, canonical-state and status-authority
  checks: **79 passed**, with 10 unittest subtests; overlaps the certification run.
- Repository Ruff baseline, strict lint/format for the new test, Python
  compilation and whitespace checks passed.
- Canonical source-integrity gate passed: five components and 21 registered
  agent identities. This gate does not establish live runtime state.
- Whole-suite collection initially reported two missing OpenTelemetry imports.
  The repository-pinned OpenTelemetry packages were then installed only in the
  isolated review environment. A full 9,000-plus-test execution, browser matrix,
  physical-device tests and deployment acceptance are not claimed here.

## Retained deliberately

- `app.entry.app` and initialization review constants are imported by workflows
  or callers despite appearing locally unused.
- The excerpt verifier's local duplicate-key hook remains with its byte-bound
  verifier identity; changing it requires review of reuse and receipt contracts.
- The A19 reviewers have similar control flow but separate source scenarios and
  evidence contracts. Removing either would remove coverage, not redundancy.
- Small dispatch/ledger parser helpers remain candidates for a separate
  contract-focused change. Broad auth, storage, queue or workflow rewrites are
  not justified by visual similarity or module size alone.
- Historical evidence, compatibility names, the 21 identities/29 responsibilities,
  provider controls, authentication, storage and recovery paths are preserved.

The largest modules remain `project_workflows.py`, `collective_intelligence.py`,
`fabric_runtime.py`, `agent_notebooks.py` and `job_queue.py`. Their size warrants
boundary and maintenance review, not automatic splitting or deletion. This
change does not assert that all duplication is eliminated, that suspicious prose
is proven AI-generated, or that the entire repository is maximally optimized.
