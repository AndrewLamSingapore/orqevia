> Portfolio authority: [ORQEVIA status](https://github.com/AndrewLamSingapore/orqevia/blob/main/STATUS.md). This document describes this repository only; it cannot override STATUS.md, the canonical architecture, or establish live deployment status.

# Read-only DeepSeek handoff

One small helper, no service and no daemon: `scripts/read-only-deepseek.ps1`.
It asks the DeepSeek API to read repository content and answer questions, while
leaving repository files unchanged. A live call transfers data externally and may incur provider usage.

## What it does

- reads only files inside the repository you point it at;
- refuses secret-like paths (`.env*`, `*.key`, `*.pem`, `id_rsa*`, `*credential*`,
  `*secret*`, `auth.json`, `hosts.yml`, `config.toml`);
- sends the selected text and question to the configured DeepSeek API only with explicit `-Path` and `-ApproveExternalReview`;
- prints DeepSeek's answer as advisory text.

## What it cannot do

- modify, create, move or delete files;
- commit, push, merge or rewrite Git history;
- run shell commands, including any command suggested by the model;
- intentionally include the configured API key in the review content (the key is
  read from the existing Codex config for authentication and is never printed);
- change operating-system state.

The system prompt states these limits explicitly, and nothing in the script turns
model output into an action.

## How Lam invokes it

From the verified ORQEVIA checkout root, first inspect the actual selected file contents and question for sensitive material. Dry-run only lists selected files and prompt length; it does not display the entire payload. Filename exclusions are not data-loss prevention. Only approve a live call if the content, destination and potential provider usage are authorized.

```powershell
powershell -NoProfile -File .\scripts\read-only-deepseek.ps1 -RepoPath . -Path scripts/check_canonical_state.py -Question "Explain what scripts/check_canonical_state.py enforces." -DryRun
```

Review specific files (comma-separated, relative to `-RepoPath`):

```powershell
powershell -NoProfile -File .\scripts\read-only-deepseek.ps1 -RepoPath . -Path STATUS.md,docs/ARCHITECTURE_V1.md -Question "Do these contradict each other? Propose a patch as text only." -ApproveExternalReview
```

Inspect the file list and prompt length without calling the API:

```powershell
powershell -NoProfile -File .\scripts\read-only-deepseek.ps1 -Question "review" -DryRun
```

Useful optional parameters: `-Model` (default `deepseek-flash`), `-MaxFiles`
(default 8), `-MaxCharsPerFile` (default 6000), `-TimeoutSeconds` (default 180).

## Configuration

The helper reuses the existing persistent Codex/DeepSeek configuration at
`%USERPROFILE%\.codex\config.toml` (`[model_providers.deepseek]`). No credential
is stored in this repository and none is embedded in the script.

## Honest status

The path is configured and a direct read-only call has been exercised from this
Dell. Provider-side usage evidence is still pending Lam's own check on the
DeepSeek Usage dashboard, so this is **CLAIMED / NOT LAM-VERIFIED**, not Verified.
The DeepSeek Codex provider is intentionally separate from CC Switch, which is not
part of the intended architecture and must be left unused.
