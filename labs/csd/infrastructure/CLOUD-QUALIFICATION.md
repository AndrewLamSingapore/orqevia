# ORQEVIA independent cloud and infrastructure qualification

Status: source candidate; no cloud account, persistent server, actual reboot, production failover or live inference is certified by this document.

## Objective and architecture

Reuse the existing logical coordinator, FastAPI gateway, Docker, receipt SDK, PostgreSQL admission, scoped identities, observability and recovery controls. ABEX and DELL remain independent owner environments; do not open their ingress or replicate owner data. First qualify one persistent, private Linux host with a synthetic receipt exercise. The next gate is the existing isolated FastAPI gateway and scoped PostgreSQL/SQLite storage, not a second coordinator. No automatic promotion or local-only policy override.

## Cloud selection and isolation

Select exactly one approved account and region for the first host. Azure global and Azure China operated by 21Vianet have distinct cloud environments; AWS global and AWS China have distinct account credentials and partitions. Check regional service availability, eligibility, connectivity from the owner's location, cost, data residency and licensing before selecting the permanent host.

Official references: [Azure China](https://learn.microsoft.com/en-us/azure/china/overview-operations), [Azure national clouds](https://learn.microsoft.com/en-us/azure/active-directory/develop/authentication-national-cloud), [AWS China credentials](https://docs.amazonaws.cn/en_us/aws/latest/userguide/accounts-and-credentials.html).

In a private directory outside Git, prepare an approved target JSON containing exactly cloud (azure-global, azure-china, aws-global aws-china, alibaba-overseas or alibaba-mainland), account (Azure subscription UUID, AWS 12-digit account or Alibaba 16-digit account), region, scope (isolated-qualification), monthly_limit_minor (integer in minor currency units), currency (CNY, SGD or USD). The owner must approve the actual budget; a metadata match does not enforce it.

Collect observed identity using the authenticated CLI in the isolated account: Azure `az account show --output json`, AWS `aws sts get-caller-identity --output json --region <approved-region>`, or Alibaba Cloud CLI `aliyun sts get-caller-identity --profile <isolated-profile> --region <approved-region>`. For Azure check `az cloud show` and verify the target location using the provider; for AWS verify the configured region and regional service availability. For Alibaba Cloud independently confirm ECS region/zone, instance availability, account eligibility, billing and permissions in the authenticated console. Put the identity response and independently checked intended region in a private JSON object with keys identity and region. Do not commit these files or credentials.

    python -m labs.csd.infrastructure.cloud_qualification target approved.json observed.json

For AWS, use a scoped IAM user or STS assumed role; the comparator rejects root, bare role ARNs and other unsupported principal forms. This is not proof of effective least privilege.

A PASS verifies metadata matching only. It does not authenticate the files, verify effective permissions, confirm regional service availability, approve deployment, enforce budget or attest the actual cloud resources. Stop on mismatch. Verify live identity again before any provider action. Use the existing [Azure ARM lab](azure/README.md) and [AWS Terraform lab](README.md#auto-3-terraform-aws); no apply until the scope, account, spend and cleanup are separately approved.

## Alibaba ECS candidate (11 December 2026)

The initial allowlist is intentionally narrow: `alibaba-overseas` permits Hong Kong (`cn-hongkong`) or Singapore (`ap-southeast-1`); `alibaba-mainland` permits Wuhan Local Region (`cn-wuhan-lr`) only. These labels describe target geography, not separate verified account partitions or eligibility. Hong Kong is the initial trial candidate, contingent on actual Wuhan connectivity, account eligibility, live availability and approved pricing. No region is selected for production. Wuhan Local Region has a single listed zone; it is not a high-availability design.

Use a dedicated least-privilege RAM identity or temporary assumed role; never root credentials. The offline comparator accepts documented RAM user and STS assumed-role ARN forms with matching account and nonempty principal ID. It rejects other forms, including root. A matching ARN does not prove least privilege or authenticate the observation. Do not store CLI credentials or real identity output in Git or chat.

Before any purchase, capture a private approved target, live identity and region observation, complete connectivity measurements from the intended owner network (latency, loss, TLS and required endpoints), and obtain an all-in quote including disk, network, backups and tax. Proposed trial: Ubuntu 24.04 LTS, 2 vCPU, 4 GB RAM, 50–80 GB SSD, no GPU, one isolated VPC, no public application ingress, restricted administration, synthetic data only. USD 30–50/month is a proposed ceiling, not an approved budget or current quote. Confirm billing alarms and independent spend controls where available; alarms are not hard caps. Check mainland real-name verification, applicable ICP and commercial licensing, data residency and cross-border obligations separately before any mainland commercial use.

References: [ECS regions](https://www.alibabacloud.com/help/en/ecs/user-guide/regions-and-zones), [GetCallerIdentity](https://www.alibabacloud.com/help/en/ram/developer-reference/api-sts-2015-04-01-getcalleridentity), [account ID](https://www.alibabacloud.com/help/en/account/check-account-id), [temporary credentials](https://www.alibabacloud.com/help/en/cli/temporary-security-credentials-sts-token).

No Alibaba infrastructure provisioning module, actual VM, budget authorization, network measurement, reboot or production release is established by this change. No AWS/Azure deployment template may be applied to Alibaba. Follow the existing C0–C6 gates and stop on missing evidence. Do not modify ABEX, DELL, Studio production configuration or offline policy.

## First persistent-host practical

Use a fresh authorized disposable Linux VM with systemd and Python 3.12, no owner data, no public ingress, and a dedicated non-login user/group named orqevia-qualification. Obtain packages and the pinned source using the approved private access/egress procedure; never copy owner credentials. Verify all destination paths are new; never overwrite an existing installation. The host unit is a reproduction of the existing CI receipt exercise, not the gateway itself.

1. Pin and review the Git revision; export only app/__init__.py, app/evidence_product.py, app/gateway_receipts.py, app/integration_records.py, app/integration_auth.py, scripts/public_execution_lab.py and labs/csd/infrastructure/receipt_service.py from that revision. Install the first six at their relative paths in /opt/orqevia-qualification; install receipt_service.py at the root of that directory. Keep all source and its Python venv root-owned and not writable by the service user. Record the revision separately. Create the venv using Python 3.12 and install the reviewed requirements using the existing CI dependency procedure (requirements.pip-security.txt with --no-deps --require-hashes, then requirements.txt). No credentials are needed.
2. Review and install [the systemd unit](orqevia-qualification.service) into /etc/systemd/system on this dedicated host only. Run systemctl daemon-reload, enable --now orqevia-qualification.service, and verify it is active and enabled. It is a boot-enabled oneshot with private networking and durable state, not a continuous API service.
3. Record the Linux boot ID from /proc/sys/kernel/random/boot_id, pinned source revision, systemctl is-active, and the receipt_service JSON from the unit journal for its current InvocationID. For the comparator use host_id_sha256 (SHA-256 of the exact /etc/machine-id file bytes, computed locally and kept private), invocation_id (the current systemd InvocationID), boot_id, revision, receipt_sha256 (from record_sha256), replay, service_active (boolean) and uid. Independently confirm the same provider instance identity before and after reboot; a matching machine-id digest is not proof of physical host identity and cloned IDs are possible. First invocation on fresh state must report replay=false. Store the record privately.
4. Obtain explicit approval for a reboot of the isolated VM; reboot using the authorized provider or host console. After reconnecting, verify the unit started automatically without manual start, the current boot ID differs, and the second journal receipt has replay=true. Capture the second record using the same schema. Run:

       python -m labs.csd.infrastructure.cloud_qualification reboot before.json after.json

   The comparator rejects missing or changed reported host digests, reused invocation IDs, same-boot restarts, revision or receipt changes, root execution, service failures and missing replay. Older six-field observations must be recollected; do not invent missing identity evidence. It compares supplied observations, not independently signed host attestation. Preserve sanitized provider reboot/boot logs and journal evidence for independent review; do not publish raw host identifiers. No actual reboot is performed by CI.
5. Keep the host isolated until separately approved gateway qualification. For a disposable lab, disable the unit and remove only the explicitly created resources after preserving sanitized evidence.

## Independent signed review (offline qualification only)

Use a dedicated Ed25519 reviewer key, never an agent-certification key or a key
held by the candidate VM. A protected operator separately supplies policy JSON
with exactly public_key_hex (32 raw public bytes encoded as lowercase hex),
public_key_sha256 (SHA-256 of those bytes), challenge (fresh 32 random bytes
encoded as hex), target_sha256 (SHA-256 of the approved target file's exact
bytes), revision, host_id_sha256, issued_at and expires_at (timezone-aware ISO
timestamps, maximum 24-hour window). Obtain the policy through an independently
trusted channel, not from the review or candidate VM. Never publish real keys,
identifiers, evidence or challenges in Git.

An independent reviewer must collect and verify the actual provider instance,
boot, invocation, and journal evidence, then sign the exact canonical bytes
returned by review_signed_bytes for a JSON object containing challenge,
target_sha256, reviewed_at, before and after. The signed object adds signature
(lowercase hex of the 64-byte Ed25519 signature). The private key remains solely
in the external reviewer's custody; no signing or key provisioning is performed
by this tool. Verify using the existing installed cryptography dependency:

    python -m labs.csd.infrastructure.cloud_qualification review review.json policy.json

The result authenticates a reviewer's bounded claim against the separate policy;
it does not authenticate a provider, attest a host, establish that the reviewer
actually observed the event, enforce spending or grant publication/deployment
authority. Use a fresh challenge for each trial, retain its use in the protected
operator record and retire it after acceptance. The tool is stateless and cannot
prevent reuse of an unchanged challenge within its validity window. No real
reviewer key is provisioned and no live independent claim is established by CI.


## Isolated model-free gateway candidate

Use only the dedicated [qualification Compose file](../../../deploy/compose.isolated-qualification.yml),
not the ABEX production Compose stack and not an overlay. It describes one
existing runtime image, one separately prepared synthetic-only external volume,
no published ports, no network, no Ollama, no model initializer, no tunnel,
no Caddy and no host bind mounts. It cannot serve an external client and
does not establish production readiness or boot-enabled operation.

On an authorized isolated Linux Docker host, review the exact candidate image
ID and source revision and prepare a new disposable volume owned by UID/GID
10001. Never reuse an ABEX, DELL or production volume. Supply
ORQEVIA_QUALIFICATION_IMAGE (reviewed local image reference),
ORQEVIA_QUALIFICATION_VOLUME (new synthetic-only volume name) and
ORQEVIA_QUALIFICATION_TOKEN (dedicated disposable value) and
ORQEVIA_QUALIFICATION_RUN (unique run identity matching the dedicated volume label) through a private
operator-controlled environment. Verify the image ID separately; the file
disables pulling but a local tag is mutable. Record the expected image ID
before launch and verify both the local reference and the created container
against that fixed value, not against a second lookup of a mutable tag.
Create a new local volume (no driver options) with a unique qualification-run
label, after checking the name does not exist. Independently verify the exact
volume name, label, driver and mount target before use; labels are operational
markers, not cryptographic proof of ownership. Use a unique project name and
reject preexisting project containers. Never relabel or chown an existing
volume to make the check pass.
From the repository root, inspect only the service names and launch:

    docker compose --env-file /dev/null -p orqevia-qualification -f deploy/compose.isolated-qualification.yml config --services
    docker compose --env-file /dev/null -p orqevia-qualification -f deploy/compose.isolated-qualification.yml up -d --no-build --pull never backend

The sole service must be backend. Access synthetic control APIs only inside
the container with an authorized local Docker administration channel. Reuse
the existing AMD64/ARM64 least-privilege qualification workflow to verify
source/image identity, denial of application writes, writable dedicated data,
zero capabilities, model unavailability, deterministic execution and recovery
through a new container identity. The current-candidate workflow also
exercises a quiesced synthetic volume backup, independent SHA-256 verification
and corruption rejection, restoration into a separately created run-owned
volume as UID 10001, then the same Compose launch and exact task/artifact
recovery checks. The source volume remains intact. This is a local disposable
backup exercise, not off-host disaster recovery or protection against a
malicious backup producer. Stop with the same Compose file/project
using down without volume deletion. Verify that the exact external volume
and its run label still exist. Verify every project container carries the
same run label before any project-wide cleanup; stop if a foreign container
is present. Delete only a separately authorized disposable
volume after verifying its run identity, never a persistent owner volume.
Do not mix this profile with production, expose ports, or infer cloud reboot
or distributed inference qualification from this test.

## Advancement gates

| Gate | Required observation |
| --- | --- |
| C0 scope | After the pause through 1 March 2027 and explicit owner authorization: actual approved isolated cloud identity, region, service availability, enforceable cost limits, data policy, cleanup and rollback. No authentication or provisioning before approval. |
| C1 persistence | New boot ID, auto-start, identical synthetic receipt and non-root replay; externally collected evidence; measure resource use on the minimum supported host |
| C2 independent service | Existing gateway entrypoint with isolated stores and scoped TLS access; verify no ABEX/DELL or model dependencies; test authenticated synthetic execution and the model-free supported task |
| C3 understand and monitor | Existing OpenTelemetry and provider metrics; redacted heartbeat, service failures, backup age, disk saturation and billing alerts; verify alert delivery from outside the host; measure cost per accepted outcome without logging raw prompts or sensitive data |
| C4 protect and recover | Scoped identity, restricted network, bounded systemd recovery of known service failures; restore from independent backup, verify evidence and roll back; no arbitrary shell, IAM edits, destructive or cross-cloud actions |
| C5 independence | Demonstrate authenticated cloud workload while both local computers are offline, with persistent receipts and measured recovery; local-only workloads remain unavailable unless independently qualified. For any public user-facing task, verify representative first-time human completion under the [interface standard](../../../docs/INTERFACE-ACCESS-STANDARD.md) before broad accessibility claims. |
| C6 expansion | Independently qualify optional OpenRouter multi-model routing and AWS Bedrock governed inference only where approved evaluations establish benefit over local execution; AgentCore only if the existing coordinator lacks a demonstrated capability that cannot be met more simply. Use existing provider interfaces, scoped server-side credentials, explicit route and data policies, hard usage limits, receipt-based cost/quality and fail-closed fallback. No required provider, silent fallback, shared credentials or cross-border transfer. |

For every gate record source revision, provider/region (sanitized), observation date, independent verification link, test outcome and limitations. Keep current coursework outcomes in [the consolidated acceptance register](CONSOLIDATED-ACCEPTANCE.md). AI-assisted code and CI do not establish personal academic competency or production readiness. SilverCare SG remains independent.
