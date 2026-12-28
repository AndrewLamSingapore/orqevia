# ORQEVIA: Governed intelligence and evidence-bounded execution

Andrew Lam — technical working paper, 27 December 2026. Not peer reviewed.

## Abstract
ORQEVIA investigates how human objectives can be translated into bounded software actions with inspectable evidence. Its source architecture separates capability selection from execution authority and distinguishes source integrity from live operational acceptance. A portable synthetic execution laboratory provides a limited reproducibility target. This paper describes the design and evaluation protocol, not a demonstrated general intelligence or production certification.

## Architecture
The documented source uses one logical coordinator, direct capability handoffs, 21 existing service identities and 29 owned responsibilities. Selection of a capability does not grant additional execution or financial authority. Supported application entrypoints and deployment contracts are recorded in the [current source state](../ORQEVIA-CURRENT-STATE.md). The private host and its operational receipts are outside the public repository.

The design separates objective and scope, authorization, capability selection, execution, receipt generation and verification. A receipt is evidence of a recorded computation or event within its stated boundary, not proof of every external assertion. Source validation, CI, deployment observation and runtime acceptance are distinct.

## Reproducible evaluation
The public laboratory computes a synthetic batch allocation using quantity 800 and capacity 70. The expected result is 12 batches and 40 unused capacity units. The evaluation checks receipt integrity and rejection of deliberately modified evidence. The portable ZIP application includes the original evidence SDK and laboratory, with no model weights, private records or provider credentials. See [reproduction protocol](RESEARCH-REPRODUCTION.md) and [portable laboratory](PORTABLE-EXECUTION-LAB.md).

## Proposed research metrics
Report task correctness, unauthorized action rejection, receipt tamper detection, recovery success, execution latency and human review effort against explicitly defined baselines. Report denominators, failures, source revision and environment. These are proposed evaluation dimensions, not measured comparative outcomes.

## Limitations and future work
The synthetic receipt is unsigned and PARTIAL. Neither the laboratory nor source integrity establishes physical execution, identity, production security, independent agent competence or scientific superiority. Independent replication, adversarial evaluation and human-centred usability assessment remain future work. No DOI or peer-review acceptance is claimed.

## Availability and citation
Official source: https://github.com/AndrewLamSingapore/orqevia

Public walkthrough: https://authority-engine-app.vercel.app/orqevia

Use [citation metadata](../CITATION.cff) and record the exact source revision. This working paper is subject to author and contributor attribution review before external archival.
