# ORQEVIA CSD infrastructure qualification — laboratory batch

Status: source implementation only. No Kubernetes cluster, Ansible runner or AWS infrastructure has been provisioned or qualified by this commit. All exercises are separate from SilverCare SG, the live ORQEVIA owner workspace, ABEX/DELL production services and existing databases. Do not use live secrets, customer data, production inventories or contexts.

## DEVOPS-4: Kubernetes offline qualification Job

This first exercise runs the actual gateway preflight and its tests in a constrained Kubernetes Job; it does NOT expose an API, establish a gateway Deployment or Service, or demonstrate scalability. Those require a later independent application canary.

From the repository root on a disposable Linux cluster:

1. Explicitly select and verify the disposable cluster context using `kubectl config current-context` and `kubectl cluster-info`. Do not proceed on a shared or production cluster. Ensure the chosen CNI enforces NetworkPolicy.
2. Confirm the lab namespace does not already exist; create it with `kubectl create namespace orqevia-csd-lab`.
3. Create the source ConfigMap using the exact reviewed source files:

       kubectl -n orqevia-csd-lab create configmap gateway-qualification-source --from-file=preflight=scripts/gateway_config_preflight.py --from-file=tests=tests/test_gateway_config_preflight.py

4. Resolve and review the Python 3.12 slim image digest with your lab image tooling; replace the lab tag in a disposable copy of the manifest with the verified digest. Record that digest. Apply the deny-all policy before starting the Job; split the two YAML documents or apply the reviewed manifest in order. Use server-side dry-run on the disposable cluster first, then apply the reviewed file. No external inference, API credentials or mounted service account token.
5. Inspect `kubectl -n orqevia-csd-lab get jobs,pods,networkpolicy`, `kubectl -n orqevia-csd-lab logs job/gateway-config-qualification` and the pod image ID. Verify Job completion, all five tests, expected fail-closed exit handling and separately verify network policy enforcement. Record source revision, context, image digest, exit status and limitations.
6. Delete only the namespace created for this lab after collecting evidence: `kubectl delete namespace orqevia-csd-lab`. Verify its removal.

## AUTO-1: Ansible administration

Use a disposable Linux machine with Python 3.12, Git and Ansible installed through your approved course procedure. From the reviewed checkout root:

    ansible-playbook -i localhost, labs/csd/infrastructure/ansible/preflight.yml --syntax-check
    ansible-playbook -i localhost, labs/csd/infrastructure/ansible/preflight.yml

Run the second command twice and capture the recap. Expect no failed tasks and changed=0. This verifies repeatable read-only administration and checks, not server configuration changes or container lifecycle automation. Do not point this playbook at a remote inventory. No privileged tasks are required.

## AUTO-3: Terraform AWS

This is a minimal private-network design, deliberately without an instance, NAT gateway, public ingress, paid service provisioning or provider credentials committed. No apply is authorized in this batch.

Use a disposable lab checkout and an approved AWS account/region. Run `terraform fmt -check`, `terraform init -backend=false`, and `terraform validate` from the aws directory; review and retain the provider lockfile. With authorized read-only planning credentials, explicitly supply the region and inspect a normal plan (do not apply). Review that the plan contains only the VPC and private subnet and no changes to existing infrastructure. Keep state and plan files out of Git. A future apply/destroy exercise requires an explicitly approved lab account, budget, quotas and cleanup review. Do not report provisioning as complete from a plan.

## Acceptance boundaries

- Kubernetes deployment, service, scaling and recovery: separate future lab using an existing approved gateway canary, not a cloned gateway.
- Ansible configuration and container lifecycle: separate future lab with disposable inventory and reversible changes.
- AWS provisioning and teardown: not executed.
- Azure AZ-104 and Applied Skills: remain separate coursework labs.
- Maintain GitHub Actions as release authority; Jenkins and these exercises are independent practical qualification evidence.
- The learner should independently reproduce and explain each exercise. Do not include real credentials or private data in coursework evidence.
