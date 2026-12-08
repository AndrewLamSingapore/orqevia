# ORQEVIA — CSD production engineering qualification

Date: 2026-12-08. Qualification programme and course mapping; no production promotion. For observed outcomes and outstanding work, consult the [consolidated CSD acceptance register](../labs/csd/infrastructure/CONSOLIDATED-ACCEPTANCE.md). The original baseline and targets below are retained for traceability.
Baseline observed: 80ee67263d342bb5c0f339233e2283194e2d4a06.
ORQEVIA is the professional API gateway; SilverCare SG is an independent academic capstone. No shared runtime, secrets, customer records, deployment or dependency.

## Scope and evidence

- Existing main CI and product source integrity passed at the baseline; this does not establish live readiness.
- The independent Django Studio candidate is retired from active source at owner direction on 8 December 2026. Its prior source and evidence remain in Git history. The independent FastAPI qualification entrypoint is the current gateway candidate.
- A Vercel Django build failure occurred at required settings initialization. Do not bypass required secrets, turn on DEBUG, use wildcard hosts, or expose the owner workspace to resolve it. Verify hosting suitability first; no deployment, billing or credential activation is authorized by this plan.
- Reuse [gateway charter](CHINA-GATEWAY-READINESS-20261207.md), existing Docker and [integration security acceptance workflow](../.github/workflows/portal-backend-auth.yml); do not expose the owner runtime.

## CSD traceability and engineering evidence

| CSD area | ORQEVIA qualification exercise | Required evidence |
|---|---|---|
| Linux fundamentals, command line and administration | Disposable Linux runtime, nonroot service, file permissions, logs and resource baseline | command transcript, resource limits, restart and denial tests |
| Python 1–4 | Configuration validation, provider contract and exception tests; exact syllabus to be confirmed | executable tests and independent explanation |
| DEVOPS-1/2, Git and semantic versioning | Reviewed changes, versioned API contracts and release/rollback | pinned revision, reviewed PR, tagged release candidate |
| DEVOPS-3, Docker and Jenkins | Reuse container acceptance; run equivalent isolated Jenkins lab | image digest, nonroot tests, CI transcript |
| DEVOPS-4, Kubernetes | Disposable cluster, service, deployment, probes and scaling | manifests, rollout, failure and rollback test |
| DEVOPS-5, CI/CD | Retain GitHub Actions and add evidence-based qualification gates as justified | test reports, pinned artifact and release approval |
| AZ-104 lab 1 ARM | isolated repeatable infrastructure | validated deployment template |
| AZ-104 lab 2 Entra ID | administrative identity lab | scoped identity proof |
| AZ-104 labs 3a/3b RBAC and Policy | least privilege and governance | denied actions and policy compliance |
| AZ-104 labs 4/5 networking and intersite | isolated VNet and connectivity lab | allowed/denied connection matrix |
| AZ-104 lab 6 traffic management | health-based routing lab | controlled fault test |
| AZ-104 lab 7 Storage | protected evidence and backups | access and restore test |
| AZ-104 lab 8 VMs | independent disposable Linux runtime | VM configuration and smoke results |
| AZ-104 labs 9a/9b/9c | compare Web Apps, Container Instances, Container Apps | isolated deployment evidence and hosting decision |
| AZ-104 labs 10/11 | recovery and monitoring | timed restore and alert evidence |
| Applied Skills | secure storage, secure networking, Azure Monitor, isolated AD DS lab | access tests, alerts and identity transcript |
| AUTO-1 Ansible | repeatable Linux and container configuration | second run idempotency and rollback |
| AUTO-2 Azure Linux | VM, monitoring, Azure Files/disks and backup | lab evidence and restore |
| AUTO-3 Terraform AWS | disposable infrastructure and portability; Azure optional | reviewed plan, apply, test and destroy receipts |

Use synthetic data only until appropriate permissions and controls are established. No new paid resources without an approved cost boundary. Jenkins, Kubernetes, AD DS and AWS are labs first, not mandatory production dependencies.

## Qualification gates (see current acceptance register for evidence)

1. P0: Pin baseline, inventory runtime and hosting scope; preserve backups, owner access, hardware and existing deployment. No public ingress to ABEX/DELL.
2. P1: Run offline configuration preflight, Python unit tests and isolated Linux/container checks. Verify candidate settings without printing secrets.
3. P2: Qualify independent staging HTTPS, authenticated requests, tenant isolation, rate and request size limits, least privilege, secret lifecycle and dependency security. No public signup or customer data.
4. P3: Qualify each provider independently with consent, synthetic requests, explicit budget, timeout and error tests, usage reconciliation and region/egress controls. Offline precedence remains mandatory; no automatic cross-provider fallback until explicitly qualified and authorized.
5. P4: Benchmark gateway-only p95, throughput and concurrency with synthetic workloads; measure recovery and verify alerts. Proposed initial targets: p95 overhead below 100 ms, concurrency 100, availability SLO 99.9%, RTO under 30 min, RPO at most 24 h; adjust against measured capacity. Targets are not guarantees.
6. P5: Validate Ansible, Terraform, Kubernetes and Azure labs in disposable environments; compare hosting options and cost. No unnecessary production dependencies.
7. P6: Independent security review, no unresolved critical findings, tested rollback and restore, documented operational limits, commercial and hosting eligibility where applicable, explicit production acceptance.

## First offline practical

From the repository root, using Python 3.12:

    python -m unittest discover -s tests -p test_gateway_config_preflight.py -v
    python -m scripts.gateway_config_preflight

The second command returns a JSON result and nonzero exit when required settings are absent or invalid. It never prints secret values, checks no credentials against a service, and performs no network or filesystem mutation. Run with an isolated staging environment only. A PASS proves configuration shape, not connectivity, key strength, tenant isolation or production readiness.

Record revision, environment, command, exit code, observed result, limitations and evidence location for each lab. The learner should independently reproduce and explain each exercise; AI-assisted changes do not establish individual assessment competency.
