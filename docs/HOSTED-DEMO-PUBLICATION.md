# Hosted demonstration candidate

The adapter in scripts/hosted_demo_adapter.py uses the real public execution lab. It is not the loopback HTTP server. It accepts bounded synthetic integers only and uses disposable ledgers. No credentials or private runtime are required.

Before hosting: review and pin a supported Gradio version, test the actual UI and queue under concurrent requests, review dependency vulnerabilities, enforce hosting resource limits, and verify no private files or secrets are present. Do not expose the full repository as the Space build context.

Allowlisted source for a Space: app/__init__.py, app/evidence_product.py, scripts/__init__.py, scripts/public_execution_lab.py, scripts/hosted_demo_adapter.py, LICENSE, a Space README and reviewed dependency manifest. Entry point: python -m scripts.hosted_demo_adapter.

Run adapter tests: python -m unittest discover -s tests -p test_hosted_demo_adapter.py -v

Public scope: unsigned PARTIAL evidence, not trusted identity or production authorization. No hosted availability is claimed until deployment and independent smoke tests succeed.
