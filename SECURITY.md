# Security policy

## Scope

Public source and synthetic examples on `main`; the protected owner workspace is not an authorized public test target. This policy does not assert production security certification or a support SLA.

## Responsible testing

Never test private agent execution, model credentials, owner records or access controls against live systems without separate written authorization. Use isolated fixtures for authorization and recovery tests. Do not perform denial-of-service testing, credential attacks, bulk data collection or destructive actions. Keep tokens, passwords, personal information and private records out of reports, issues, commits and screenshots.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting feature if enabled. Otherwise, use the [portfolio contact pathway](https://authority-engine-app.vercel.app/contact) to request a private reporting channel; do not submit exploit details or secrets through the public contact form or public issues. Provide the affected revision, a minimal safe reproduction with synthetic data, impact and suggested mitigation after a private channel is agreed. Do not publish sensitive details before coordination.

## Verification

Review findings against the exact affected revision. Separate source review, isolated test results, deployment acceptance and independent security assessment. A passing build is not a security certification.
