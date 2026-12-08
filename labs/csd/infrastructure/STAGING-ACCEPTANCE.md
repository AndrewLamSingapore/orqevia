# Historical Studio staging acceptance (retired)

Date: 2026-12-08. Scope: independent Studio candidate only, not the protected owner runtime or an external model-routing API. No SilverCare SG integration.

## Observed evidence

- Foundation source/CI passed at revision 303bbb6493c5d797668f1234ff1c2170f84c359e: https://github.com/AndrewLamSingapore/orqevia/actions/runs/48000843239.
- Vercel's Django candidate reported no configured environment variables in the authorized metadata listing (including zero hidden production variables), no READY deployments returned by the queried listing, and DJANGO_SETTINGS_FAILED during build. Its observed deployment region was iad1. These facts do not establish the state of the existing owner runtime.
- Existing Studio isolated acceptance succeeded at a different source revision: https://github.com/AndrewLamSingapore/orqevia/actions/runs/47995880325. Current qualification must be rerun.

## Decision

Do not inject dummy production secrets, reuse owner databases, relax HTTPS or authentication, expose the development server, or promote the failed Vercel candidate. Retain its configuration for review; no new paid service or public deployment. Prioritize the existing private Linux/Gunicorn/PostgreSQL container workflow using synthetic data. This is not a decision to permanently abandon Vercel or move the owner runtime.

The existing workflow now explicitly checks the configuration validator using Python 3.12 and an empty environment before the pinned compiler, non-root container, restricted database role, and recovery tests. The new step is deliberately local and requires no live credentials. A passing preflight establishes shape only.

## Next gates

1. Review the stacked qualification PR and verify the exact revision's container workflow results, including its actual TLS and recovery evidence.
2. For a persistent independent staging environment, approve hosting region, cost limit, network boundary and dedicated PostgreSQL instance; use a secret store and least-privilege identities. No ABEX/DELL production credentials.
3. Test tenant isolation, authentication, rate limits, quotas, request bounds, logging redaction, recovery and rollback. Keep public signup and external inference disabled until their separate gates are met.
4. Qualify model routing and provider integrations separately from Studio. No automatic fallback or paid calls without the required authorization and evidence. Passing Studio tests do not establish the production API gateway's provider reliability.

CSD mapping: Linux and Python diagnostics; Docker container execution; Git/CI versioned evidence; AZ-104 networking, identities, compute, monitoring and recovery; Ansible/Terraform repeatability. Record independent learner evidence, not just AI-assisted source edits.

Owner-directed retirement, 8 December 2026: this record is historical evidence only. Django Studio source and dedicated CI are removed from the active candidate. Do not deploy it or provision its credentials. FastAPI gateway qualification and PostgreSQL quota controls remain active; no historical data is deleted.
