# Independent AI profile · 自主人工智能

## Objective
No mandatory dependency on American AI companies or any hosted model provider. Prefer Python deterministic computation; use locally hosted, independently qualified non-US model weights when generation is required. Chinese-language quality is a distinct qualification criterion. The strict profile blocks all cloud model calls in the existing governed cloud execution and shared text adapter paths, including Chinese cloud calls. Direct Chinese commercial APIs may be evaluated separately, never as a silent fallback.

## Isolated configuration (candidate, not a deployment)
Set ORQEVIA_INDEPENDENT_AI=1 and ORQEVIA_LOCAL_ONLY=1. Explicitly configure ORQEVIA_FAST_MODEL, ORQEVIA_DEEP_MODEL, ORQEVIA_EVALUATOR_MODEL and ORQEVIA_EMBED_MODEL to already-installed, reviewed exact model names. ORQEVIA_INDEPENDENT_MODEL_ALLOWLIST must contain the exact names in a nonempty JSON string array. No names are supplied as default. Existing Gemma defaults will not be accepted unless the operator explicitly approves those names; for the non-US-weight objective do not approve Gemma, Llama or US-origin derived checkpoints. Name matching is an admission control, not a verification of nationality or model lineage.

Verify model publisher, base lineage, license, digest and offline availability; measure representative Chinese and English tasks and resource/thermal ceilings in a disposable environment. Enforce host/container egress deny and disable model-server cloud features. Loopback/Compose address checks alone do not prove network isolation. Do not download weights, replace active models, change hardware, expose credentials or activate billing as part of this source change.

## Acceptance
Run python -m unittest discover -s tests -p test_local_inference_policy.py -v. Verify the independent profile rejects missing/unapproved local names, forces local-only, blocks direct cloud streams before secret lookup, and runs the existing offline execution lab with no model/account. Audit all other network paths and actual deployed configuration before claiming full independence. Preserve historical provider code and receipts for compatibility and recovery until dependency review justifies retirement. Vercel/GitHub, cloud hosting, silicon and software supply-chain independence are separate goals. No production change or 10/10 claim.

## China cloud opt-in (implemented source; live qualification pending)

Set ORQEVIA_CHINA_CLOUD=1 with ORQEVIA_LOCAL_ONLY=0. The independent model allowlist and local endpoint validation still apply. Set ORQEVIA_LOCAL_ONLY=1 to force offline operation. Invalid switches fail closed. The four implemented pinned mainland text adapters are DeepSeek, Qwen, Kimi and GLM, each requiring a qualified enabled catalog entry, explicit provider selection, CLOUD_PERMITTED classification, and positive reserved cost within the authorized ceiling. Queue and dispatch selection exclude cloud routes outside this explicit four-adapter allowlist; the generic frontier and HF QA paths are disabled in this profile. Shared cloud streams require a scoped governed admission. No implicit provider fallback; an unavailable cloud request fails transparently, and deterministic/local tasks remain available separately. Each route requires separate official endpoint, price and capability evidence and live qualification. No provider activated, credential obtained, paid call or mainland deployment verified. Existing catalog and data locality checks remain in force; network-wide egress and full bypass testing remain release gates.

China cloud applies the conservative context and cost check even without optional task-budget configuration. The action receipt records selected provider/model, authorized ceiling and reservation. No automatic provider fallback. Estimates are not actual charges; actual provider usage must be reconciled separately.

## Qwen China mainland adapter — source candidate

Qwen's direct Beijing shared pay-as-you-go endpoint is supported by the official [endpoint overview](https://help.aliyun.com/zh/model-studio/base-url) and [Chat API contract](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions/). The fixed adapter uses the documented chat format, no OpenAI SDK or American endpoint. Workspace-specific Beijing endpoints are recommended by the provider but require a separate reviewed binding. An explicitly enabled QUALIFIED catalog entry must supply actual selected model, dated official capability and price evidence, context/output bounds, and isolated DASHSCOPE_API_KEY. No automatic fallback or implicit paid usage. Mock wire tests do not certify real provider availability, current price, model quality or credentials. Kimi and GLM also have separate implemented source adapters; see below.

### Chinese model-policy workspace

The owner-scoped model observation panel has a Chinese/English switch. Policy status distinguishes configured local roles, disabled or prohibited cloud providers and routes needing explicit authorization. Missing policy metadata remains unknown. No credential identifiers or endpoint fields are projected. The view is read-only, not a provider-selection or execution control. China-cloud dispatch also rechecks the catalog binding immediately before transport; blocked health inventory entries do not resolve credentials. Full workspace localization and real provider qualification remain outstanding.

### Kimi mainland candidate

The [official China Chat API](https://platform.kimi.com/docs/api/chat) specifies the pinned mainland endpoint, max_completion_tokens (replacing deprecated max_tokens), streaming usage and cached_tokens. The adapter implements only single-request text inference. It does not claim multi-turn preserved thinking, tool use or coding-plan compatibility. Actual selected model and official price/capability evidence are required before activation. Mock tests validate the request and accounting contract, not real inference or prices. The GLM chat reference was subsequently verified; see the separate candidate below. No credential or live provider has been activated.

### GLM mainland candidate

The [official chat-completions contract](https://docs.bigmodel.cn/api-reference/模型-api/对话补全) documents the mainland BigModel endpoint, SSE termination, max_tokens and final usage. Use only an explicitly qualified text model with operator-reviewed current price and capability evidence and a separate ZHIPUAI_API_KEY reference. No automatic provider fallback. Mock tests exercise the pinned endpoint and token usage; they are not proof of live inference, real charges, model quality or mainland carrier reachability.


## Live qualification boundary — 5 December 2026

Source policy and adapter files were inspected at main revision `d155565e9efee6f636e84439e30b392d23bccab4`. All four direct text endpoints are represented in the exact admission allowlist. Official endpoint documentation was rechecked; this is a documentation observation, not authenticated connectivity or a provider SLA.

| Route | Pinned chat endpoint | Official reference |
| --- | --- | --- |
| DeepSeek | `https://api.deepseek.com/chat/completions` | [API docs and pricing](https://api-docs.deepseek.com/quick_start/pricing/) |
| Qwen | `https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions` | [Beijing regional access](https://www.alibabacloud.com/help/en/model-studio/regions/) |
| Kimi | `https://api.moonshot.cn/v1/chat/completions` | [China chat API](https://platform.kimi.com/docs/api/chat) |
| GLM | `https://open.bigmodel.cn/api/paas/v4/chat/completions` | [Chat API](https://docs.bigmodel.cn/api-reference/模型-api/对话补全) |

Alibaba recommends a workspace-specific Beijing domain for production; the existing shared mainland domain remains documented. Do not substitute arbitrary endpoint strings or relax the exact admission binding. A workspace endpoint needs a separately reviewed binding. No model IDs, price assumptions or credentials are added by this documentation.

Before any live qualification: verify account eligibility, model and region, data handling and current pricing; obtain an explicit positive spending ceiling; run only synthetic non-sensitive prompts through the existing governed route; compare actual token charges, failure and retry behavior, Chinese/English accuracy and latency. Keep strict offline precedence, no fallback and no live configuration changes until acceptance. Host/carrier acceptance and provider accounts remain separate release gates.


## DeepSeek-only evaluation — dated preparation, not activation

5 December 2026: the selected cloud evaluation candidate is DeepSeek only. Qwen, Kimi, GLM and OpenAI remain unactivated; strict offline operation retains precedence. The official [model and pricing reference](https://api-docs.deepseek.com/quick_start/pricing/) identifies `deepseek-flash` as the API model name, currently mapped to DeepSeek-V4.1-Flash-1017. The provider documents a 1M-token context and a 384K-token maximum output; these are provider limits, not authorized job budgets. The [thinking controls](https://api-docs.deepseek.com/guides/thinking_mode/) and [chat contract](https://api-docs.deepseek.com/api/create-chat-completion/) specify explicit `thinking: {"type":"disabled"}` for non-thinking chat. The merged adapter already supplies this field, streaming usage and the exact requested output cap.

The published peak USD rates per million tokens at this observation are 0.30 uncached input, 0.006 cached input and 1.20 output. Use the higher peak rates for conservative reservation, even where off-peak discounts may apply. Recheck the official price and model mapping immediately before any authorized test. Provider accounting and actual account charges remain distinct.

An operator-supplied desktop direct-API test report records successful authentication, bounded English and Chinese responses, streaming, usage accounting and rejection of invalid credentials/model. This is reported preliminary evidence, not independently retrieved provider logs, governed queue acceptance, a reconciled invoice, or permission to send further requests. No account identifier, credential, private prompt or billing balance belongs in public evidence.

For a separately authorized disposable governed evaluation, use the existing queue and cloud execution path, not a direct-adapter bypass. Reuse an existing provider credential locally without exporting it to a public repository or log. Review official data-handling and regional terms first; use synthetic prompts only. Establish a temporary isolated catalog binding only after reviewing the qualification prerequisites; never mark the production catalog qualified merely to make a test pass. Set explicit provider/model, CLOUD_PERMITTED, R0, a small output cap, a finite positive reservation and ceiling within the remaining owner-approved total, and zero retries in both the catalog and submitted job. Do not configure fallback providers. Check offline denial and insufficient-budget denial without transport or secret resolution. Record selected provider/model, usage, actual retries, request identity, computed cost and sanitized outcome receipt; reconcile account billing privately. Stop on ambiguity, a failed check, exhausted budget or unexpected routing; do not automatically repeat a chargeable call. Leave all production activation templates unchanged until the governed evidence and owner acceptance are complete.


## Fleet continuity and peer evidence — qualification candidate

All 21 registered identities belong to the local registry, not to a model
provider account. Their persistence and task authority remain separate from
the model used for an inference. The existing notebook prompt helper can
retrieve its own private records and owner-promoted organization knowledge;
it does not automatically read other private notebooks or unrelated project
records. Lexical retrieval is the fallback when embeddings are unavailable.
This is a bounded source candidate, not evidence that all agents can perform
all duties without a provider.

For the optional collective reasoning path, set
`ORQEVIA_COGNITIVE_BOARD_ENABLED=1` only on an isolated local-only candidate
with a separately generated notebook administrator credential and the bound
collective service. Verify owner access, private isolation, disputed findings,
retrieval omissions and local inference before rollout.

Acceptance requires all 21 identities to perform representative duties with
host/container network egress denied, pinned and licensed installed weights,
provider accounts unavailable, persistent state restored after restart, and
owner stop/revocation controls still functioning. Separate synthetic tests of
identity, peer retrieval and deterministic execution are not this operational
acceptance. Preserve backups and do not delete historical evidence. No provider
account, deployment configuration or hardware has been changed by this source
candidate.
