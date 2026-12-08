# Infrastructure execution in disposable CI

For all current execution outcomes, including Jenkins, Linux service recovery, Ansible configuration/container lifecycle, Kubernetes orchestration/network enforcement and cloud qualification gaps, see the [consolidated acceptance register](CONSOLIDATED-ACCEPTANCE.md).

The initial infrastructure workflow runs the localhost Ansible playbook twice, checks Terraform formatting and schema with a mocked AWS provider, and runs the non-root Python qualification Job on a temporary kind cluster. Tool downloads and image pulls are normal CI setup. It uses no cloud credentials, production inventory, public gateway or external inference. The image digest is resolved and recorded for each run, not fixed across revisions. CI uses disposable runners and removes the local cluster on exit. See the [reproduction guide](README.md). Mock Terraform tests are not real AWS provisioning. No SilverCare SG integration.
