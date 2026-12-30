# JSON and contribution-ledger boundary review — 31 December 2026

Baseline: `98c6613bd2cf3fe12e14c1ed3685dad782742abd`.

This follow-up reads current canonical source and the earlier repository inventory.
The recursive tree contains 2,693 entries and is not truncated. This is a focused
contract review, not a fresh behavioral audit of every file or deployment.

## Findings and changes

1. Python's JSON decoder converts overflowing exponent tokens such as `1e999`
   to infinity even when parse_constant rejects literal Infinity and NaN.
   Structured output's numeric type check previously accepted that value.
   A finite parse_float hook now rejects overflow at every JSON depth, before
   schema acceptance; direct number-schema validation also rejects nonfinite floats.
2. Decoder RecursionError and other ValueError failures previously escaped the
   StructuredResult rejection path. They now become StructuredOutputError and
   follow the existing bounded rejection/repair logic.
3. ContributionLedger used SQLite's transaction context without explicitly closing
   its owned connection. Every owned database operation now nests closing and the
   existing transaction context; raw _connect compatibility, database path, timeout,
   row factory and existing commit/rollback policy remain unchanged.
4. Boolean True previously satisfied isinstance(units, int) and could be counted
   as a contribution. Counts now require an exact integer within the existing range.
5. The existing contribution-ledger suite was absent from the canonical named test
   list. It is now included alongside structured-output checks.

Added 31 parameterized regression cases across the existing two test files:
nonfinite exponents, finite-number compatibility, parser exhaustion and decoder
failure, invalid repaired numbers, exact count validation, connection closure
after each success/failure path, failed-insert integrity and rollback.

## Validation status

The shell executor was unavailable during this follow-up. Source changes are
published for the existing isolated GitHub CI to execute; no local test pass,
whole-repository execution or performance improvement is claimed in this report.
Use the exact PR head and its Actions receipts for resulting test conclusions.

## Scope retained

Existing compute-ledger, document-revision, architecture and memory candidates
remain separate. No migrations, provider activation, private-host operation,
credentials, historical evidence deletion or owner-only Verified promotion.
Historical exceptions and public _connect return behavior are preserved.
Further parser consolidation needs explicit compatibility review because error
types, messages, precision and size/depth limits differ among callers.
