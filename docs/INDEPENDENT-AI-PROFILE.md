# Independent AI profile · 自主人工智能

## Objective
No mandatory dependency on American AI companies or any hosted model provider. Prefer Python deterministic computation; use locally hosted, independently qualified non-US model weights when generation is required. Chinese-language quality is a distinct qualification criterion. The strict profile blocks all cloud model calls in the existing governed cloud execution and shared text adapter paths, including Chinese cloud calls. Direct Chinese commercial APIs may be evaluated separately, never as a silent fallback.

## Isolated configuration (candidate, not a deployment)
Set ORQEVIA_INDEPENDENT_AI=1 and ORQEVIA_LOCAL_ONLY=1. Explicitly configure ORQEVIA_FAST_MODEL, ORQEVIA_DEEP_MODEL, ORQEVIA_EVALUATOR_MODEL and ORQEVIA_EMBED_MODEL to already-installed, reviewed exact model names. ORQEVIA_INDEPENDENT_MODEL_ALLOWLIST must contain the exact names in a nonempty JSON string array. No names are supplied as default. Existing Gemma defaults will not be accepted unless the operator explicitly approves those names; for the non-US-weight objective do not approve Gemma, Llama or US-origin derived checkpoints. Name matching is an admission control, not a verification of nationality or model lineage.

Verify model publisher, base lineage, license, digest and offline availability; measure representative Chinese and English tasks and resource/thermal ceilings in a disposable environment. Enforce host/container egress deny and disable model-server cloud features. Loopback/Compose address checks alone do not prove network isolation. Do not download weights, replace active models, change hardware, expose credentials or activate billing as part of this source change.

## Acceptance
Run python -m unittest discover -s tests -p test_local_inference_policy.py -v. Verify the independent profile rejects missing/unapproved local names, forces local-only, blocks direct cloud streams before secret lookup, and runs the existing offline execution lab with no model/account. Audit all other network paths and actual deployed configuration before claiming full independence. Preserve historical provider code and receipts for compatibility and recovery until dependency review justifies retirement. Vercel/GitHub, cloud hosting, silicon and software supply-chain independence are separate goals. No production change or 10/10 claim.

## China cloud opt-in (source candidate)

Set ORQEVIA_CHINA_CLOUD=1 with ORQEVIA_LOCAL_ONLY=0. The independent model allowlist and local endpoint validation still apply. Set ORQEVIA_LOCAL_ONLY=1 to force offline operation. Invalid switches fail closed. The first permitted cloud route is the existing pinned DeepSeek text adapter, only with a qualified enabled catalog entry, explicit provider selection, CLOUD_PERMITTED classification, and positive reserved cost within the authorized ceiling. Queue and dispatch selection exclude other cloud routes; the generic frontier and HF QA paths are disabled in this profile. Shared cloud streams require a scoped governed admission. No implicit provider fallback; an unavailable cloud request fails transparently, and deterministic/local tasks remain available separately. Qwen cloud, Kimi and GLM require their own reviewed adapters, official endpoints, price and capability evidence. No provider activated, credential obtained, paid call or mainland deployment verified. Existing catalog and data locality checks remain in force; network-wide egress and full bypass testing remain release gates.

China cloud applies the conservative context and cost check even without optional task-budget configuration. The action receipt records selected provider/model, authorized ceiling and reservation. No automatic provider fallback. Estimates are not actual charges; actual provider usage must be reconciled separately.

## Qwen China mainland adapter — source candidate

Qwen's direct Beijing shared pay-as-you-go endpoint is supported by the official [endpoint overview](https://help.aliyun.com/zh/model-studio/base-url) and [Chat API contract](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions/). The fixed adapter uses the documented chat format, no OpenAI SDK or American endpoint. Workspace-specific Beijing endpoints are recommended by the provider but require a separate reviewed binding. An explicitly enabled QUALIFIED catalog entry must supply actual selected model, dated official capability and price evidence, context/output bounds, and isolated DASHSCOPE_API_KEY. No automatic fallback or implicit paid usage. Mock wire tests do not certify real provider availability, current price, model quality or credentials. Kimi and GLM remain unimplemented candidates.

### Chinese model-policy workspace

The owner-scoped model observation panel has a Chinese/English switch. Policy status distinguishes configured local roles, disabled or prohibited cloud providers and routes needing explicit authorization. Missing policy metadata remains unknown. No credential identifiers or endpoint fields are projected. The view is read-only, not a provider-selection or execution control. China-cloud dispatch also rechecks the catalog binding immediately before transport; blocked health inventory entries do not resolve credentials. Full workspace localization and real provider qualification remain outstanding.

### Kimi mainland candidate

The [official China Chat API](https://platform.kimi.com/docs/api/chat) specifies the pinned mainland endpoint, max_completion_tokens (replacing deprecated max_tokens), streaming usage and cached_tokens. The adapter implements only single-request text inference. It does not claim multi-turn preserved thinking, tool use or coding-plan compatibility. Actual selected model and official price/capability evidence are required before activation. Mock tests validate the request and accounting contract, not real inference or prices. The GLM chat reference was subsequently verified; see the separate candidate below. No credential or live provider has been activated.

### GLM mainland candidate

The [official chat-completions contract](https://docs.bigmodel.cn/api-reference/模型-api/对话补全) documents the mainland BigModel endpoint, SSE termination, max_tokens and final usage. Use only an explicitly qualified text model with operator-reviewed current price and capability evidence and a separate ZHIPUAI_API_KEY reference. No automatic provider fallback. Mock tests exercise the pinned endpoint and token usage; they are not proof of live inference, real charges, model quality or mainland carrier reachability.
