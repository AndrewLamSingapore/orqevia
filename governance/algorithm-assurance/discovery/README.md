# Pinned ecosystem discovery — 2026-12-10

This inventory covers every non-directory Git tree entry in all ten visible active public repositories at observed default-branch commits. JARVIS PRIME is retired. Repository tree completeness does not imply function-level or algorithm completeness. Every entry carries its path, object SHA, size (if available), mode and heuristic classification. No repository code was executed or inspected by tree enumeration.

Run `python -B scripts/algorithm_discovery.py` to validate the snapshot. For a local clone containing the pinned commit, run `python -B scripts/algorithm_discovery.py --repository AndrewLamSingapore/velyqua --checkout /path/to/velyqua > symbols.json`. The scanner reads pinned Git objects, not the working tree, does not execute repository source, extracts Python function definitions with AST and provides lexical candidates for JS/TS/SQL/shell. Other categories, languages, large files, parsing failures, generated code and top-level logic require manual review. The output is not a certification receipt. Repeat for all ten clones; review each candidate and classify actual algorithm, ownership, invariants and verification obligations. No claim of complete symbol discovery or qualified algorithms is made.

The 19-entry seed registry remains the manually identified subset; this is its exhaustive tree-level discovery input, not a replacement for the independent qualification gate.

## CI execution

The assurance workflow validates the inventory then runs a ten-repository matrix in isolated runners. Each target is fetched as a bare Git repository at the pinned commit; no product checkout, dependency installation, source execution, credentials or deployment is needed. Results are per-repository JSON symbol-candidate and summary artifacts with SHA-256 report digests. The scanner is best-effort and intentionally never claims complete algorithm discovery. Artifact retention is 30 days; durable qualification evidence is a separate future step.

## Structural graph candidate

The next workflow increment parses Python with AST and JS/TS with TypeScript 5.9.3 (version and integrity taken from the existing VELYQUA lockfile). It produces revision-bound symbol-candidate passports and file-to-symbol containment and unresolved import/call-reference edges. No target code or target dependencies are executed. This is not a resolved cross-repository dependency graph, an algorithm classification, or a certification. SQL and shell remain lexical; other categories require review. All passports begin unverified, and purpose, complexity and criticality require adjudication.
