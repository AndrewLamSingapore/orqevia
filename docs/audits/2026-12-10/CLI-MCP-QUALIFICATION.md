# CLI and MCP qualification — staged engineering, 10 December 2026

Baseline: 26990d0d1ebd3b8f899fdd4987803935044639a7. Source candidate only.
No host installation, credential access, provider request, service restart,
new permission, or live certification is implied.

## Phase 1 — local operator and review hardening

Keep the existing ORQEVIA Core, 21 identities, 29 responsibilities and F09
tool allowlist. The operations CLI defaults to observation; explicit start
remains available. Recovery volume discovery is scoped to the selected
Compose project and rejects ambiguous candidates. The advisory review
wrapper uses bounded relative file selection, refuses redirected ancestry,
requires HTTPS without redirects and respects local-only inference flags.
Selected file content still requires explicit data-classification review
before external transmission; filename exclusions are not a DLP system.
Synthetic tests use disposable files and dry-run only.

## Phase 2 — independent inventory on ABEX and DELL

Follow [the host discovery runbook](../2026-12-07/HOST-CLI-MCP-AUDIT.md).
Run its discovery script once on each actual host under normal operator
authority. There are 27 command-name candidates in that script, not a
verified installation count. Enumerate additional project-local commands
and MCP configurations privately using the observed client version.
Retain raw evidence locally; export sanitized receipts only.

For each CLI record: host identity, executable ownership and origin, exact
version, source revision, command scope, configuration status, authentication
category, benign test, duration, resource limits, outcome and evidence hash.
For each MCP server additionally record: owning client, safe server alias,
transport, protocol version, reviewed package or endpoint identity, tool
schema digest, scoped permissions, revocation procedure and observed test.
Never export raw configuration, credentials, session state or private URLs.

Status vocabulary: UNKNOWN, DISCOVERED, VERSION_VERIFIED, CONFIGURED,
CONNECTED, FUNCTIONALLY_TESTED, DENIED, RETIRED. Do not promote a state
without a dated receipt; do not infer local installations from ChatGPT tools.

## Phase 3 — controlled protocol qualification

F09 currently dispatches two internal tools. It is not proof of a general
external MCP transport. Reuse F09, ConnectorRegistry and existing ownership
contracts; do not create a competing coordinator. Before adding a transport,
inspect the actual installed clients and approved servers; choose the
protocol version and SDK based on compatibility and independently review
the dependency closure. First use a synthetic read-only server in an isolated
environment. Test initialization, capability negotiation, paginated tool
discovery, schema and output validation, cancellation, timeouts, connection
loss, stale schema, revoked authority and untrusted tool results. Deny
unknown operations. No generic shell or blanket agent permission is granted.

## Phase 4 — completion criteria

- Each discovered CLI and MCP server has a distinct, evidence-bound disposition.
- All 138 scripts in the dated source inventory are classified individually,
  then reconciled against the current source revision and additional scripts.
- Production open-access state is independently observed; retain existing
  authenticated boundaries and never modify live access as part of discovery.
- Privileged Docker, update, storage, signing and cloud paths have independent
  safety and recovery acceptance; remaining changes require their owning tests.
- Each of 21 agents is assessed against its actual role and separately
  authorized tools, not an all-tools grant.
- Source, test, merge, deployment and physical-host evidence remain distinct.
- No paid operations, credential changes, new production services, retired
  integrations, or destructive host changes are authorized by this runbook.

Remaining work: host receipts, complete per-script review, verified image
provenance and rollback, process timeout qualification, approved MCP server
and transport selection, independent adversarial and runtime acceptance.
