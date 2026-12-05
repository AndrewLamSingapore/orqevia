# DeepSeek governed evaluation — 5 December 2026

## Scope

One disposable, bounded, governed DeepSeek text call through the existing
queue/cloud execution path (`app.cloud_execution.execute_cloud`), with a
temporary isolated catalog binding. This is not a production activation and no
production catalog or activation template was changed.

- Source revision: `bd78405a58c3c7c2dc552a11daa2cb35096045b0`
- Provider/model: `deepseek_chat` / `deepseek-flash`
- Policy: `ORQEVIA_CHINA_CLOUD=1`, `ORQEVIA_INDEPENDENT_AI=1`,
  `ORQEVIA_LOCAL_ONLY=0`
- Admission: `CLOUD_PERMITTED`, `R0`, zero retries, no fallback providers
- Budget: reserved `$0.001`, ceiling `$0.01`, output cap `32` tokens
- Prompt: synthetic only — `SYNTHETIC ONLY: reply exactly 'ok' and nothing else.`

## Fail-closed preflight checks (no transport, no secret resolution)

| Check | Result |
| --- | --- |
| Offline denial (`ORQEVIA_LOCAL_ONLY=1`) | PASS (`LOCAL_ONLY_POLICY`) |
| Insufficient-budget denial (`estimated_cost_usd=0`) | PASS (`CHINA_CLOUD_ADMISSION_DENIED`) |

## Live governed result

| Field | Value |
| --- | --- |
| Input tokens | 20 |
| Output tokens | 1 |
| Actual computed cost (USD) | 0.0000072 |
| Retries | 0 |
| Fallback used | false |
| Output | `ok` |
| Reported model | `deepseek-flash` |
| Provider response id | `99f9b59b-3bb3-478a-9420-582a28d516a0` |
| Cost basis | `provider_usage_x_catalog_rates` |
| Billing status | `unreconciled` |
| Latency (s) | 2.14 |

The provider response id and reported model were captured from the governed
ledger. The provider request id was not returned by the upstream response.
Account billing has not yet been reconciled against the provider dashboard and
remains `unreconciled`; that reconciliation is a separate private owner step.

## Honest status

This is a single bounded synthetic governed call, not a provider SLA,
carrier/host acceptance, or production readiness claim. No credential,
account identifier, or billing balance is included. All production activation
templates remain unchanged.
