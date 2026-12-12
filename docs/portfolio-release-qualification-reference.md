# PRI-002 reference qualification evaluator

Stacked on PRI-001. The pure Python reference evaluates caller-supplied normalized observations and returns an unsigned deterministic receipt: HOLD, NO_DEPLOY_IDENTICAL_ARTIFACT, or REVIEW_READY. All results deny publication authority. No provider calls, credentials, live discovery, queue, artifact staging or production writes are implemented.

The caller must authenticate inventory, required check configuration, exact source/artifact provenance and quota independently; the module cannot establish whether supplied evidence is true. A positive result is not release approval. Non-Vercel products remain held until an appropriate target-specific adapter is defined.

Run the synthetic contract tests from the repository root:
`python -m unittest discover -s tests -p test_portfolio_release_qualification.py -v`

Next: authenticated read-only inventory/check adapters with pagination, protected policy configuration, immutable artifact receipts and negative integration tests. No bypass of existing repository protections or external deployment.
