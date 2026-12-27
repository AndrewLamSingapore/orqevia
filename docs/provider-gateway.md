# Provider gateway candidate

This extends ORQEVIA's existing provider catalog, cloud executor, queue budgets,
circuit boundary and outcome records. It creates no agent registry, dispatcher,
treasury or paid account. The shipped activation template has an empty `models`
array. Nothing selects, enables or probes an external provider automatically.

## Execution admission

Paid and unverified external provider execution is retired. An existing catalog,
credential reference, historical qualification receipt, or environment flag does
not authorize a new external call. Configured external entries are disabled.
Local execution retains capability, locality, token/time and concurrency limits.
Historical external receipts and trusted settlement remain read-only evidence;
there is no runtime spend estimation, reservation or price-based routing.

Separate Owner authorization and new independently verified admission evidence
are required before any external provider may be enabled.

## Durable submission idempotency

The existing queue accepts an optional bounded `idempotency_key`. Its digest is
scoped to canonical agent and atomically bound to the submitted request and job
in the existing queue database. An identical retry returns the original job;
a changed request rejects the key. Keys are not provider secrets, and only hashes
are stored. Concurrent duplicate submissions and restart reuse are tested.
This is local submission protection; no undocumented upstream exactly-once or
refund guarantee is claimed. The existing cloud-worker lease/replay boundary is
unchanged.

## Read-only technical usage

Authenticated provider usage exposes recorded technical attempt status, token
counts where available, attribution and timing. No monetary totals or estimated
charges are computed. Legacy accounting records are preserved; this is not a
database migration. Integration request quotas and local resource limits remain.

The treasury lane's `SIMULATED` wallet and settlement balances are a separate
domain and are never combined with model billing. Unit fixtures explicitly use
`MOCK_CONTRACT_FIXTURES`; they cannot qualify live inference, normal-role agent
work, actual usage, funding, production rollout or 21/21 runtime readiness.

## ABEX CLI and DigitalOcean preparation

The read-only host audit found an existing Codex CLI and working ChatGPT sign-in.
No CLI update, credential file change, default change or API request was required.
ChatGPT CLI authentication is not a provider API key and does not imply OpenAI
API billing access, DeepSeek entitlement or an email-linked funding source.

`deploy/digitalocean/provider-boundary.preparation.json` records architecture and
ownership boundaries only. It is deliberately not a deployable app specification:
the current runtime has local transport gates, SQLite/WAL and local durable
records. App Platform local disks are ephemeral; a cloud storage/transport design
and its independent acceptance are still required before moving ownership.
No resource, account, payment method, domain, firewall rule or storage migration
was created or changed.

## Primary references

- [OpenAI Responses streaming](https://developers.openai.com/api/docs/guides/streaming-responses)
- [Codex authentication](https://developers.openai.com/codex/auth)
- [DeepSeek Chat Completions schema](https://api-docs.deepseek.com/api/create-chat-completion/)
- [DeepSeek error codes](https://api-docs.deepseek.com/quick_start/error_codes/)
- [DigitalOcean app specification](https://docs.digitalocean.com/products/app-platform/reference/app-spec/)
- [DigitalOcean runtime secrets](https://docs.digitalocean.com/products/app-platform/how-to/use-environment-variables/)
- [DigitalOcean storage constraints](https://docs.digitalocean.com/products/app-platform/how-to/store-data/)
