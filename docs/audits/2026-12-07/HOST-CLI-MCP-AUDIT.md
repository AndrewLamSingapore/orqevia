# Physical-host CLI and MCP evidence collection

Scope: read-only inventory on each authorized ABEX and DELL host. This is a runbook, not a completed host audit. Execute from the actual local operator environment with its normal access; do not escalate privileges or use a remote connector as proof of local installations.

## 1. Host and source identity

Record UTC observation time, host label (ABEX or DELL), OS version, Git revision and clean/dirty status, owning repository, runtime image revision and service identity. Keep absolute private paths, account details, addresses, and raw operational receipts local; publish only a sanitized summary.

## 2. Installed command-line tools

Inventory each candidate using local command resolution. Compare executable/package origin, installed version and ownership with the repository lock or dated tooling inventory. Distinguish missing, present, version verified, authenticated, operationally tested, and retired. Presence alone never proves capability.

Candidates: codex, git, gh, docker, ollama, hf, higgsfield, python, py, node, npm, pnpm, corepack, uv, ruff, pytest, playwright, pwsh, powershell, wsl, psql, supabase, cloudflared, caddy, aws, az; inspect known project-local wrappers and any additional commands identified by the operator. A candidate name is not an installation claim. Codex DeepSeek authoring environment must be assessed separately from the ordinary Codex CLI and the ORQEVIA provider adapter.

Safe first pass on Windows, showing command names and resolution only:
```powershell
$names = 'codex','git','gh','docker','ollama','hf','higgsfield','python','py','node','npm','pnpm','corepack','uv','ruff','pytest','playwright','pwsh','powershell','wsl','psql','supabase','cloudflared','caddy','aws','az'
foreach ($name in $names) {
  $matches = @(Get-Command $name -All -ErrorAction SilentlyContinue)
  [pscustomobject]@{Name=$name; Found=($matches.Count -gt 0); Types=(@($matches.CommandType | Sort-Object -Unique) -join ','); MatchCount=$matches.Count}
}
```
This does not run the resolved commands or reveal paths. For version checks, first verify executable identity and documented read-only version syntax individually; do not blindly execute wrappers or unknown binaries. Do not print environment variables, expanded Compose configuration, authentication tokens, command history or process arguments.

## 3. MCP inventory — distinguish four scopes

- ORQEVIA F09 Tool & MCP Fabric: current reviewed source contract.
- Local MCP configuration of each actual developer client: Codex, any separate DeepSeek workflow, desktop clients and other authorized IDEs.
- Actual locally hosted MCP server processes or approved remote MCP endpoints.
- ChatGPT-connected tools: separate account-scoped service, not proof of installation on ABEX/DELL.

Consult the installed client's own documented configuration and safe listing mechanism at its observed version. Review configuration privately; do not upload raw TOML/JSON, auth state, headers, arguments, environment values, server URLs containing credentials, or full paths. Record only a safe server alias, owning client, transport category (stdio or HTTP if applicable), package/version or source identity, enabled status, authentication category without credential values, allowed tool scopes, and tested result.

First establish configuration evidence without starting servers. Then, only for individually reviewed and authorized connections, check benign discovery and a non-mutating synthetic operation; distinguish configured, connected, tools enumerated and functionally verified. Unknown or untrusted servers stay unexecuted. Do not initiate OAuth, change permissions, install packages, make paid requests, or re-enable retired integrations as part of inventory. An empty list in one client does not mean the entire estate has no MCP servers.

## 4. Runtime and recovery

Use selected-field Docker inventory and existing health/recovery evidence rather than full environment or container inspection. Record process and service identity, source/image binding, health scope, data ownership, model routing, optional Fabric status, and backup/restore evidence. Never stop, restart, prune, rename, migrate or delete services during this audit. No unapproved spending. Do not access private customer payloads to demonstrate isolation.

## 5. Sanitized result register

One row per host/client/tool/server/component:
host label | owning client | component | version/source revision | configured | installed | enabled | connected | non-mutating check | authorization scope | observed UTC | evidence reference | limitation.

Use UNKNOWN for missing evidence. Store raw evidence locally under existing access controls. Only publish redacted receipts after review. A historical receipt is not a live result, and a source listing is not a functional check. Preserve all existing service and account boundaries.

## Completion

Compare both hosts against the canonical source inventory, identify duplicate or retired components without removing them, reconcile source and actual versions, and obtain explicit scoped qualification for remaining unknowns. Separately verify portable independent runtime before making the customer platform depend on any of these capabilities.
