# ORQEVIA research and reproduction

ORQEVIA (奥启维亚) is Andrew Lam's governed AI orchestration software project. This guide is a research entry point, not a peer-reviewed paper or a claim of production readiness.

## Research question

How can bounded software execution produce inspectable evidence of results while distinguishing human authorization, model recommendations, deterministic computation and independent verification?

## Reproduce the baseline

Use a disposable checkout at a recorded commit, Python 3.12, and the [public execution laboratory](../README.md#independent-local-execution-laboratory).

```sh
python -m scripts.public_execution_lab --quantity 800 --units 70
python -m unittest discover -s tests -p test_public_execution_lab.py -v
```

Expected calculation: 12 batches, 40 unused capacity units. Record the actual output, test results, source revision, Python version and execution environment. Check that a deliberately altered receipt is rejected. A mismatch is a failed reproduction, not an outcome to suppress.

For portable distribution, follow the [ZIP application build and isolation instructions](PORTABLE-EXECUTION-LAB.md). For MCP qualification, consult the [dated protocol tests](audits/2026-12-10/CLI-MCP-QUALIFICATION.md).

## Evidence limitations

The synthetic calculation and integrity checks do not establish physical execution, production security, identity, general AI reliability, commercial adoption or scientific superiority. The local batch receipt is unsigned and PARTIAL. Report failures and negative findings as well as successes.

## Citation and archival readiness

Use [CITATION.cff](../CITATION.cff) and record the exact tested commit. Before depositing a versioned release in an external archive, confirm contributor attribution, license compliance, artifact checksums, secret exclusion and independent reproducibility. No DOI, peer review or external archive acceptance is claimed.

## Official sources

- [Source repository](https://github.com/AndrewLamSingapore/orqevia)
- [Public walkthrough](https://authority-engine-app.vercel.app/orqevia)
- [Current source state](../ORQEVIA-CURRENT-STATE.md)
- [Technical assessment](../TECHNICAL_ASSESSMENT.md)
