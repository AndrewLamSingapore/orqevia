# ORQEVIA independent cloud and infrastructure qualification

Status: source candidate; no cloud account, persistent server, actual reboot, production failover or live inference is certified by this document.

## Objective and architecture

Reuse the existing logical coordinator, FastAPI gateway, Docker, receipt SDK, PostgreSQL admission, scoped identities, observability and recovery controls. ABEX and DELL remain independent owner environments; do not open their ingress or replicate owner data. First qualify one persistent, private Linux host with a synthetic receipt exercise. The next gate is the existing isolated FastAPI gateway and scoped PostgreSQL/SQLite storage, not a second coordinator. No automatic promotion or local-only policy override.

## Cloud selection and isolation

Select exactly one approved account and region for the first host. Azure global and Azure China operated by 21Vianet have distinct cloud environments; AWS global and AWS China have distinct account credentials and partitions. Check regional service availability, eligibility, connectivity from the owner's location, cost, data residency and licensing before selecting the permanent host.

Official references: [Azure China](https://learn.microsoft.com/en-us/azure/china/overview-operations), [Azure national clouds](https://learn.microsoft.com/en-us/azure/active-directory/develop/authentication-national-cloud), [AWS China credentials](https://docs.amazonaws.cn/en_us/aws/latest/userguide/accounts-and-credentials.html).

In a private directory outside Git, prepare an approved target JSON containing exactly cloud (azure-global, azure-china, aws-global or aws-china), account (Azure subscription UUID or AWS 12-digit account), region, scope (isolated-qualification), monthly_limit_minor (integer in minor currency units), currency (CNY, SGD or USD). The owner must approve the actual budget; a metadata match does not enforce it.

Collect observed identity using the authenticated CLI in the isolated account: Azure `az account show --output json`, or AWS `aws sts get-caller-identity --output json --region <approved-region>`. For Azure check `az cloud show` and verify the target location using the provider; for AWS verify the configured region and regional service availability. Put the identity response and independently checked intended region in a private JSON object with keys identity and region. Do not commit these files or credentials.

    python -m labs.csd.infrastructure.cloud_qualification target approved.json observed.json

A PASS verifies metadata matching only. It does not authenticate the files, verify effective permissions, confirm regional service availability, approve deployment, enforce budget or attest the actual cloud resources. Stop on mismatch. Verify live identity again before any provider action. Use the existing [Azure ARM lab](azure/README.md) and [AWS Terraform lab](README.md#auto-3-terraform-aws); no apply until the scope, account, spend and cleanup are separately approved.

## First persistent-host practical

Use a fresh authorized disposable Linux VM with systemd and Python 3.12, no owner data, no public ingress, and a dedicated non-login user/group named orqevia-qualification. Obtain packages and the pinned source using the approved private access/egress procedure; never copy owner credentials. Verify all destination paths are new; never overwrite an existing installation. The host unit is a reproduction of the existing CI receipt exercise, not the gateway itself.

1. Pin and review the Git revision; export only app/__init__.py, app/evidence_product.py, app/gateway_receipts.py, app/integration_records.py, app/integration_auth.py, scripts/public_execution_lab.py and labs/csd/infrastructure/receipt_service.py from that revision. Install the first six at their relative paths in /opt/orqevia-qualification; install receipt_service.py at the root of that directory. Keep all source and its Python venv root-owned and not writable by the service user. Record the revision separately. Create the venv using Python 3.12 and install the reviewed requirements using the existing CI dependency procedure (requirements.pip-security.txt with --no-deps --require-hashes, then requirements.txt). No credentials are needed.
2. Review and install [the systemd unit](orqevia-qualification.service) into /etc/systemd/system on this dedicated host only. Run systemctl daemon-reload, enable --now orqevia-qualification.service, and verify it is active and enabled. It is a boot-enabled oneshot with private networking and durable state, not a continuous API service.
3. Record the Linux boot ID from /proc/sys/kernel/random/boot_id, pinned source revision, systemctl is-active, and the receipt_service JSON from the unit journal for its current InvocationID. For the comparator use boot_id, revision, receipt_sha256 (from record_sha256), replay, service_active (boolean) and uid. First invocation on fresh state must report replay=false. Store the record privately.
4. Obtain explicit approval for a reboot of the isolated VM; reboot using the authorized provider or host console. After reconnecting, verify the unit started automatically without manual start, the current boot ID differs, and the second journal receipt has replay=true. Capture the second record using the same schema. Run:

       python -m labs.csd.infrastructure.cloud_qualification reboot before.json after.json

   The comparator rejects same-boot restarts, revision or receipt changes, root execution, service failures and missing replay. It compares supplied observations, not independently signed host attestation. Preserve sanitized provider reboot/boot logs and journal evidence for independent review; do not publish raw host identifiers. No actual reboot is performed by CI.
5. Keep the host isolated until separately approved gateway qualification. For a disposable lab, disable the unit and remove only the explicitly created resources after preserving sanitized evidence.

## Advancement gates

| Gate | Required observation |
| --- | --- |
| C0 scope | Actual approved isolated cloud identity, region, service availability, cost cap and cleanup |
| C1 persistence | New boot ID, auto-start, identical synthetic receipt and non-root replay; externally collected evidence |
| C2 independent service | Existing gateway entrypoint with isolated stores and scoped TLS access; verify no ABEX/DELL or model dependencies; test authenticated synthetic execution |
| C3 understand and monitor | Existing OpenTelemetry and provider metrics; redacted heartbeat, service failures, backup age, disk saturation and billing alerts; verify alert delivery from outside the host |
| C4 protect and recover | Scoped identity, restricted network, bounded systemd recovery of known service failures; restore from independent backup, verify evidence and roll back; no arbitrary shell, IAM edits, destructive or cross-cloud actions |
| C5 independence | Demonstrate authenticated cloud workload while both local computers are offline, with persistent receipts and measured recovery; local-only workloads remain unavailable unless independently qualified |
| C6 expansion | Independently qualify authorized cloud inference and portability only if justified; no automatic provider fallback, shared credentials or silent cross-border data transfer |

For every gate record source revision, provider/region (sanitized), observation date, independent verification link, test outcome and limitations. Keep current coursework outcomes in [the consolidated acceptance register](CONSOLIDATED-ACCEPTANCE.md). AI-assisted code and CI do not establish personal academic competency or production readiness. SilverCare SG remains independent.
