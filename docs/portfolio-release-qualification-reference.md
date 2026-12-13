# PRI-002 reference qualification evaluator

Stacked on PRI-001. The pure Python reference evaluates caller-supplied normalized observations and returns an unsigned deterministic receipt: HOLD, NO_DEPLOY_IDENTICAL_ARTIFACT, or REVIEW_READY. All results deny publication authority. No provider calls, credentials, live discovery, queue, artifact staging or production writes are implemented.

The caller must authenticate inventory, required check configuration, exact source/artifact provenance and quota independently; the module cannot establish whether supplied evidence is true. A positive result is not release approval. Non-Vercel products remain held until an appropriate target-specific adapter is defined.

Run the synthetic contract tests from the repository root:
`python -m unittest discover -s tests -p test_portfolio_release_qualification.py -v`

Next: authenticated read-only inventory/check adapters with pagination, protected policy configuration, immutable artifact receipts and negative integration tests. No bypass of existing repository protections or external deployment.

## v2 candidate

The existing evaluator now requires a separate reviewed required-check policy (`required_checks_by_repository`) and explicit assessment, isolated artifact-bound canary and compatible recovery evidence. The recovery target must match the observed deployed artifact. Missing policy or evidence yields HOLD, including through planning and reservation. This remains a normalized-input reference: policy and receipt authenticity must be independently established. Non-Vercel targets remain outside this evaluator's release scope. No production mutation or automatic promotion is implemented.

## v3 candidate

Preserves original check completion time separately from collection, rejects inconsistent or expired timing, and binds successful review receipts to validated underlying evidence digests, reviewed check names, inventory, quota and recovery identity. Different successful evidence for the same candidate holds planning rather than silently selecting the first. The content digest is not a signature; independent provenance and publication authority remain outside this reference.
