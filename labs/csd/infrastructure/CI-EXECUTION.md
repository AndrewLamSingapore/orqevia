# Infrastructure execution in disposable CI

The workflow executes the existing localhost Ansible playbook twice, checks Terraform formatting and schema and runs a mocked AWS plan, and runs the existing non-root Python qualification Job on a temporary kind Kubernetes cluster. It uses the reviewed source revision, no cloud credentials, no production host inventory and no public gateway. Tool downloads and container image pulls are normal CI setup; no external inference calls.

Ansible: two successful runs with changed=0 establish repeatable read-only checks, not configuration-management convergence on actual servers. Terraform: mock provider assertions establish configuration behavior only; no actual AWS plan/apply, cost or provisioning. Kubernetes: the Job, server validation, image digest and policy object are tested; actual CNI policy enforcement, application Deployment/Service, scaling and rollback are separate. The runtime image digest is resolved and recorded for each CI run, not yet fixed across revisions. CI uses disposable hosted runners and the local cluster is deleted on exit.

Relevant CSD coverage: Linux, Python, Git, DevOps-4, AUTO-1 and AUTO-3. Actual Azure labs, Jenkins execution, persistent staging and independent learner assessment remain separate. No SilverCare SG integration. Verify workflow results before reporting execution as passed.
