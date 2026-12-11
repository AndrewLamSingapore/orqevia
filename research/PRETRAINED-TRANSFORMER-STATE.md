# Pretrained transformer state transfer — candidate qualification

Status: implementation candidate, not verified until the linked CI report passes. No production runtime changes, no ABEX/DELL execution, no private prompts. The existing learned activation fabric remains a separate synthetic experiment.

## Reproduction
Use a disposable Python 3.12 CPU environment. Install torch==2.8.0 from the official CPU wheel index, transformers==4.57.1, safetensors==0.6.2 and huggingface-hub==0.35.3. Run:

    python research/pretrained_transformer_state.py run pretrained-state-report.json

The first step downloads the Apache-2.0 DistilGPT2 model from a pinned revision and verifies its published weights SHA-256. Subsequent subprocesses load locally, with Hugging Face offline settings. These are not OS-level egress controls or a complete supply-chain audit. Dependency versions are research pins, not a production security attestation.

Sources: https://huggingface.co/distilbert/distilgpt2/tree/2290a62682d06624634c1f46a6ad5be0f47f38aa and https://huggingface.co/docs/transformers/v4.57.1/cache_explanation.

## Scientific acceptance
Ten fictional, domain-labelled prefixes are used. Separate processes produce all-layer attention K/V tensors, reconstruct cache and compute continuation logits using only suffix tokens, and independently recompute the reference from prefix plus suffix. The producer/receiver interface carries a safetensors file and a bounded manifest, not original prompt text. This is same-checkpoint computational continuation, not transfer of weights, learned knowledge, hidden chain of thought, or cross-model interoperability. A common source module contains the public fixture text; the experiment establishes interface semantics, not isolation against a malicious receiver.

Acceptance: full suffix logits maximum absolute error <= 0.001, identical top-1 at each suffix position, zero-cache and suffix-only controls differ from the full reference by > 0.01, and three malformed metadata checks reject. Compare cache size to raw prefix text size; no bandwidth, latency or intelligence improvement claim. Report per-case outcomes even if the aggregate gate fails. No tensors are retained as CI artifacts.

## Maturity register
| Gate | Required proof | Current state |
| --- | --- | --- |
| P1 | Pretrained weights pinned and real cache export/import | Candidate; CI required |
| P2 | Separate checkout/runner transfer with authenticated identity, fresh nonce, TTL and replay rejection | Not established |
| P3 | All ten owning repositories use compatible pinned adapters; 90 ordered pairs tested on independently sourced fixtures | Not established |
| P4 | Second model family, independently evaluated alignment/bridge versus text and same-model baselines | Not established |
| P5 | Threat model, tenant isolation, encryption, revocation, resource limits, audit, reproducible dependencies and security review | Not established |
| P6 | Measured latency, bandwidth, cost, task quality, recovery, monitored canary, rollback and independently observed deployment | Not established |

The ten labels represent ORQEVIA, Authority Engine, VELYQUA, VELYQUA Website, THE PORTAL, Living Worlds, Sky Tablet, Maxwell Operations Toolkit, Flask Portfolio and the founder profile. They are test fixtures, not ten deployed consumers. ORQEVIA owns the protocol; each domain retains its execution authority. Authority Engine should publish dated evidence only after CI completes. Mirror publication requires independently checked source parity. Never publish private tensors, token IDs, credentials, or actual user data; KV can encode recoverable input information. SHA-256 integrity is not peer authentication. A production receiver must authenticate and authorize before allocating or decoding payloads. Cross-checkpoint cache compatibility is denied by default.

No merge, public production rollout or live configuration update is authorized by a passing research test alone.
