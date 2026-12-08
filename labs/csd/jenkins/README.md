# ORQEVIA CSD lab — Linux, Git, Python, Jenkins and CI

This lab is independent of SilverCare SG and the protected ORQEVIA runtime. It uses only the standard library, synthetic configuration and a reviewed Git checkout. No API keys, PostgreSQL instance, inference calls, production access or cloud deployment are required. Git checkout and Jenkins installation require their normal network/access arrangements; run the tests offline thereafter where practical.

Current evidence: see the [consolidated CSD acceptance register](../infrastructure/CONSOLIDATED-ACCEPTANCE.md), including the successful isolated Jenkins controller/pipeline exercise. The following is a reproduction guide; independent learner execution and production deployment are separate.

## Setup and demonstration

1. On an isolated disposable Linux VM or lab agent, install Git, Python 3.12 and Jenkins using the school's approved procedure. Do not expose Jenkins publicly; do not mount production directories, credentials or the host Docker socket.
2. Configure a disposable Jenkins agent with label `orqevia-csd-lab`. Confirm `uname -s`, `python3.12 --version` and `git --version`.
3. Create a Pipeline job using Pipeline script from SCM, the ORQEVIA repository and the reviewed qualification revision; set Script Path to `labs/csd/jenkins/Jenkinsfile`. Do not build unreviewed branches or add deployment credentials. Use a read-only SCM identity if required.
4. Run the build with `CSD_NEGATIVE_TEST=false`. If Jenkins has not yet discovered the parameter, use the initial default build. Verify the checked-out commit, Python version, all unit-test results and expected exit code 1 with an empty configuration environment. Require overall SUCCESS.
5. Run the same pinned revision with `CSD_NEGATIVE_TEST=true`. Require the normal stages to pass and the deliberate negative stage to fail with exit code 1; require overall FAILURE. A controller/checkout error or a different exit code is not acceptance.
6. Run the same revision again with `CSD_NEGATIVE_TEST=false` and require overall SUCCESS, demonstrating recovery from a failed build.
7. Independently reproduce the unit tests from a Linux terminal, explain why the preflight must fail closed, and record sanitized console output, revision, runtime and date.
8. Destroy or shut down the lab when finished. Retain sanitized course evidence only.

The existing GitHub Actions canonical CI remains the release test authority. Jenkins is a separate CSD competency exercise, not a replacement or production dependency. A checked-in Jenkinsfile is not evidence of an executed Jenkins build.

## Evidence record

For each of the three runs retain the checked-out full commit SHA, Jenkins controller and agent versions, build number/URL, stage results, sanitized console log, final result and UTC timestamp. Do not copy credentials, environment dumps or live records into the evidence. The instructor must be able to reproduce the sequence SUCCESS → expected FAILURE → SUCCESS. If Jenkins cannot execute the pipeline, record BLOCKED rather than substituting a GitHub Actions result.

## Gateway deployment decision

The Django Studio candidate is retired. Use the independent FastAPI gateway qualification entrypoint `app.gateway_qualification:app` and the existing `.github/workflows/portal-backend-auth.yml` for scoped synthetic authentication, quota, budget and TLS integration evidence. This Jenkins exercise runs only the offline configuration preflight; it does not start that gateway or deploy the owner workspace. No new credentials, paid infrastructure, public ingress, external inference or live deployment are authorized by this lab. The owner workspace and SilverCare SG remain independent.
