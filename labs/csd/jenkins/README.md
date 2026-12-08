# ORQEVIA CSD lab — Linux, Git, Python, Jenkins and CI

This lab is independent of SilverCare SG and the protected ORQEVIA runtime. It uses only the standard library, synthetic configuration and a reviewed Git checkout. No API keys, PostgreSQL instance, inference calls, production access or cloud deployment are required. Git checkout and Jenkins installation require their normal network/access arrangements; run the tests offline thereafter where practical.

## Setup and demonstration

1. On an isolated disposable Linux VM or lab agent, install Git, Python 3.12 and Jenkins using the school's approved procedure. Do not expose Jenkins publicly; do not mount production directories, credentials or the host Docker socket.
2. Configure a disposable Jenkins agent with label `orqevia-csd-lab`. Confirm `uname -s`, `python3.12 --version` and `git --version`.
3. Create a Pipeline job using Pipeline script from SCM, the ORQEVIA repository and the reviewed qualification revision; set Script Path to `labs/csd/jenkins/Jenkinsfile`. Do not build unreviewed branches or add deployment credentials. Use a read-only SCM identity if required.
4. Run the build. Verify the checked-out commit, Python version, all unit-test results and expected exit code 1 with an empty configuration environment.
5. Independently reproduce the unit tests from a Linux terminal, explain why the preflight must fail closed, and record sanitized console output, revision, runtime and date.
6. Destroy or shut down the lab when finished. Retain sanitized course evidence only.

The existing GitHub Actions canonical CI remains the release test authority. Jenkins is a separate CSD competency exercise, not a replacement or production dependency. A checked-in Jenkinsfile is not evidence of an executed Jenkins build.

## Gateway deployment decision

The Studio backend's development Dockerfile uses Django runserver. Do not expose it or promote it to production. The existing `studio/Dockerfile`, pinned Gunicorn requirement, `gateway.pilot_wsgi`, private pilot settings and `.github/workflows/studio-independent-acceptance.yml` already provide a separate synthetic TLS container qualification pathway. Reuse and verify that pathway first; do not create another runtime or weaken required settings. Inspect its actual workflow result for the selected commit before claiming acceptance.

The pilot is loopback-only, synthetic, and requires explicit opt-in and its dedicated database runtime role. It is not an external API service. Vercel hosting suitability, the build error, real staging secrets, PostgreSQL connectivity, API ingress and customer-facing controls remain separate decisions. No new credentials, paid infrastructure, public ingress or live deployment are authorized by this lab.
