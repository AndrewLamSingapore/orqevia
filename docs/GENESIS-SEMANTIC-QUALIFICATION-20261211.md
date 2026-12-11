# GENESIS independent semantic qualification protocol

Status: source candidate; no new local model execution or independent certification claimed.

## Historical evidence

The archived October 23, 2026 receipt in
`docs/evidence/orqevia2-20261023/nli-standard-qualification.json`
records a local NLI run on 16 designed English premise/claim pairs.
The recorded top-label accuracy is 14/16, confident coverage 15/16,
and confident accuracy 13/15. Both confident errors are neutral cases
classified as contradictions (12 and 13); no confident false entailment.
This is historical evidence, not evidence of current host or model health.
The new regression suite replays these recorded observations without
calling the model.

## Independent evaluation procedure

1. An external custodian selects and labels previously withheld,
   non-sensitive cases covering entailment, contradiction, neutrality,
   quantifiers, negation, temporal scope, entity identity and missing
   information. Resolve label ambiguity before freezing both manifests.
   Freeze the input and label SHA-256 values separately, and register
   acceptance thresholds and class counts before observing predictions.
2. Provide only the input array of objects with id, premise and claim
   fields to an isolated operator; retain labels separately. The existing
   pinned local EntailmentEngine verifies model artifacts before inference.
   The operator must independently confirm host isolation and resource
   budgets. No automatic downloads or external model fallback.
3. On an explicitly approved isolated host with the existing model
   configured, invoke:
   `python -m scripts.qualify_semantic_holdout observe inputs.json INPUT_SHA`
   with ORQEVIA_BENCHMARK_ISOLATED_HOST=1. Retain stdout as observations.json,
   then freeze its SHA-256. This environment flag alone is not proof of
   isolation. Failed runs must be retained, not silently omitted.
4. The independent custodian receives the frozen observations and scores:
   `python -m scripts.qualify_semantic_holdout score inputs.json INPUT_SHA labels.json LABEL_SHA observations.json OBS_SHA`.
   Labels are a JSON mapping from case id to entailment, contradiction or
   neutral. Retain complete case-level results, confusion matrix, abstention
   coverage, confident errors, timing and the three manifest digests.
   Report exact counts, per-class coverage and errors before interpreting
   accuracy. Avoid treating rounded ties as confident decisions.
5. Independently authenticate the host identity, candidate revision,
   model artifacts, execution receipt, dataset custody and predeclared
   acceptance criteria. The scorer does not authenticate any of these
   merely by checking a hash or an observation's self-reported identity.

## Admission boundaries

No automatic knowledge publication, model retraining, runtime rollback,
Library skill admission, or execution authority. Evidence must pass the
existing applicable Academy/Library approval process. Do not treat an NLI
label as factual truth. Never promote model assertions into facts merely
because they are confident or structurally valid.

A new blind evaluation is still blocked by the absence of an independently
controlled dataset, authenticated host access and external evaluator
receipts. No ABEX or DELL changes were made. The local inference benchmark
and its resource limits remain unchanged.
