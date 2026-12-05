# Independent AI profile · 自主人工智能

## Objective
No mandatory dependency on American AI companies or any hosted model provider. Prefer Python deterministic computation; use locally hosted, independently qualified non-US model weights when generation is required. Chinese-language quality is a distinct qualification criterion. The strict profile blocks all cloud model calls in the existing governed cloud execution and shared text adapter paths, including Chinese cloud calls. Direct Chinese commercial APIs may be evaluated separately, never as a silent fallback.

## Isolated configuration (candidate, not a deployment)
Set ORQEVIA_INDEPENDENT_AI=1 and ORQEVIA_LOCAL_ONLY=1. Explicitly configure ORQEVIA_FAST_MODEL, ORQEVIA_DEEP_MODEL, ORQEVIA_EVALUATOR_MODEL and ORQEVIA_EMBED_MODEL to already-installed, reviewed exact model names. ORQEVIA_INDEPENDENT_MODEL_ALLOWLIST must contain the exact names in a nonempty JSON string array. No names are supplied as default. Existing Gemma defaults will not be accepted unless the operator explicitly approves those names; for the non-US-weight objective do not approve Gemma, Llama or US-origin derived checkpoints. Name matching is an admission control, not a verification of nationality or model lineage.

Verify model publisher, base lineage, license, digest and offline availability; measure representative Chinese and English tasks and resource/thermal ceilings in a disposable environment. Enforce host/container egress deny and disable model-server cloud features. Loopback/Compose address checks alone do not prove network isolation. Do not download weights, replace active models, change hardware, expose credentials or activate billing as part of this source change.

## Acceptance
Run python -m unittest discover -s tests -p test_local_inference_policy.py -v. Verify the independent profile rejects missing/unapproved local names, forces local-only, blocks direct cloud streams before secret lookup, and runs the existing offline execution lab with no model/account. Audit all other network paths and actual deployed configuration before claiming full independence. Preserve historical provider code and receipts for compatibility and recovery until dependency review justifies retirement. Vercel/GitHub, cloud hosting, silicon and software supply-chain independence are separate goals. No production change or 10/10 claim.
