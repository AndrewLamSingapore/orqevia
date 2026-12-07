# ORQEVIA Data — version history and restoration acceptance contract

Status: proposed next implementation; not a deployed or qualified capability.
Technology: Python, Django 5.2 LTS, PostgreSQL 17, PostgreSQL row-level security. The self-hosted Supabase alternative is evaluated separately in PR #234. Do not create a second authoritative data store.

## Required semantics

- Snapshot each successfully replaced application payload with its original immutable generation and revision, atomically in the same database transaction as the update. Cover both existing JSON API writes and Studio writes; a UI-only archive is insufficient.
- Authorize every history read and restore against the current authenticated owner and application generation. Enforce owner-scoped RLS and non-bypass runtime privileges, not client-supplied ownership.
- Restore is a new validated write at the next revision, not a rollback of revision counters or ownership. Preserve the previous current payload in history and reject stale expected generations/revisions.
- Duplication creates a fresh generation and independent history; never silently copy another application's audit history.
- Permanent deletion must handle archived payloads consistently with the stated retention and privacy policy. Deleted/recreated application identifiers must never expose the old generation.
- Define and test bounded archive retention and storage quotas before public use. A suggested prototype cap is 20 prior revisions per application, subject to explicit retention review. Do not claim immutable audit compliance.
- Existing API and UI operations, record editing, archive creation, pruning and deletion must remain transactionally consistent under concurrent requests.

## Acceptance gates

1. Create, edit twice, restore an earlier payload, verify new monotonic revision and archive content.
2. Cross-account direct database/API/UI access denied, including forged generation and archive identifiers.
3. Stale restore and concurrent update reject without partial history writes.
4. Failed payload validation leaves current state and history unchanged.
5. JSON API and Studio archive parity; duplicate and permanent deletion behavior verified.
6. Fresh and upgraded disposable PostgreSQL migration tests, retention boundary tests and export/restore portability.
7. Responsive history interface with actual revision labels, timestamps, restore confirmation and error/empty states; verify via desktop/mobile browser tests.
8. Separate production role privileges, backup/restore, security review and no real customer exposure before approval.

This is an engineering acceptance contract, not an implementation or a claim of production readiness. No existing Supabase projects or physical PCs may be modified by the qualification work.
