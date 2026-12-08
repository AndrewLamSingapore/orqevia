# Read-only initial inventory. No command execution or config content reads.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('ABEX','DELL')]
    [string]$HostLabel
)
$ErrorActionPreference = 'Stop'
$names = @('codex','deepseek','git','gh','docker','ollama','hf','higgsfield',
    'python','py','node','npm','pnpm','corepack','uv','ruff','pytest',
    'playwright','pwsh','powershell','wsl','psql','supabase','cloudflared',
    'caddy','aws','az')
$commands = @(
    foreach ($name in $names) {
        $matches = @(Get-Command -Name $name -All -ErrorAction SilentlyContinue)
        [ordered]@{
            name = $name
            resolution = if ($matches.Count -gt 0) {'FOUND'} else {'NOT_RESOLVED'}
            command_types = @($matches | ForEach-Object { [string]$_.CommandType } | Sort-Object -Unique)
            match_count = $matches.Count
            installed_version = 'UNKNOWN'
            authenticated = 'UNKNOWN'
            operational = 'UNKNOWN'
        }
    }
)
# Candidate config locations only. Never read or expose paths, aliases, values,
# credentials, command arguments, URLs, or environment content.
$locations = @()
if ($HOME) {
    $locations += @{client='Codex'; path=(Join-Path $HOME '.codex/config.toml')}
    $locations += @{client='Cursor'; path=(Join-Path $HOME '.cursor/mcp.json')}
}
if ($env:APPDATA) {
    $locations += @{client='VS Code user'; path=(Join-Path $env:APPDATA 'Code/User/mcp.json')}
    $locations += @{client='Claude Desktop'; path=(Join-Path $env:APPDATA 'Claude/claude_desktop_config.json')}
}
$configs = @(
    foreach ($item in $locations) {
        $state = 'UNKNOWN'
        try {
            $state = if (Test-Path -LiteralPath $item.path -PathType Leaf -ErrorAction Stop) {
                'CANDIDATE_FILE_PRESENT'
            } else {'CANDIDATE_FILE_NOT_FOUND'}
        } catch { $state = 'UNKNOWN' }
        [ordered]@{
            client = $item.client
            config_file_observation = $state
            server_count = 'UNKNOWN'
            configured_servers = 'UNKNOWN'
            connected = 'UNKNOWN'
            functional = 'UNKNOWN'
        }
    }
)
[ordered]@{
    schema = 'orqevia.host-tool-discovery.v1'
    declared_host_label = $HostLabel
    observed_utc = [DateTime]::UtcNow.ToString('o')
    shell_version = $PSVersionTable.PSVersion.ToString()
    scope = 'COMMAND_RESOLUTION_AND_CANDIDATE_CONFIG_PRESENCE_ONLY'
    host_identity_verified = $false
    commands = $commands
    candidate_mcp_client_configs = $configs
    limitations = @(
        'Resolution is not installation or functional verification.',
        'Candidate config absence does not prove no MCP servers exist.',
        'No CLI was invoked and no configuration contents were read.',
        'Host label is operator-supplied; independent identity evidence is required.',
        'Custom client paths, local wrappers, project-level configuration and remote servers require separate review.'
    )
} | ConvertTo-Json -Depth 7
