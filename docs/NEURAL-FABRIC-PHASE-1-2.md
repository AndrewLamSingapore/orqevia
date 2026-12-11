# Neural Fabric phase 1.2 — exploratory qualification

2026-12-11. Research only; ABEX and DELL excluded. No production changes,
external model downloads, paid calls, or new authority. Parent experiment:
PR #666, head 3f78ad56be909560e45527fd064c8455db6e69de.

## Off-host observations

The separately transcribed v1 eight-parameter classifier reproduced the
original 253/256 result and parameter SHA-256
3cdabe32ad4a299ca6ef9ed6247e4384739b3035058d0354ea713586157374ca.
Across twelve seeds 20261211 through 20261222, original capacity-holdout
counts were 253,253,249,253,250,251,250,251,249,253,251,252.

A stronger split excludes both held-out quantities and capacities from
training. For fold i=1..4, hold out range(i,33,4) in both dimensions.
Train on the Cartesian product of remaining values (576 pairs); test on
the held-out Cartesian product (64 pairs); mixed pairs are unused.
Use the original 100 epochs, initialization and learning rate. Twelve seeds
per fold yield 3072 evaluations of 256 distinct test pairs, not 3072
independent examples.

| Fold | Latent correct (of 768) | Binary/text/JSON correct |
| --- | ---: | ---: |
| 1 | 738 | 768 |
| 2 | 745 | 768 |
| 3 | 752 | 768 |
| 4 | 749 | 768 |
| Total | 2984 (97.1354%) | 3072 (100%) |

No message and zero states each 2304/3072; random states 2181/3072.
Opposite-label counterfactual 310/2976 (capacity 32 excluded because no
opposite label exists). Counterfactual is not an ordinary accuracy baseline.

Raw bytes over the 256 distinct test pairs: latent 2048, binary uint8 256,
decimal text 440, compact JSON 3768. No framing or transport measured.
Binary is 8x smaller than the latent payload and exact. Preserve deterministic
computation as the default for this task. No superiority or production claim.

The split is deliberately stronger but known to the experiment designer.
This is not a blind evaluation, LLM interoperability test, or independently
reviewed product qualification. The evidence was generated outside GitHub CI;
a reproducible checked-in harness and independent reviewer are next gates.

## Upstream qualification

- https://github.com/Gen-Verse/LatentMAS — declared Apache-2.0;
  https://proceedings.mlr.press/v306/zou26k.html
- https://github.com/thu-nics/C2C — declared Apache-2.0;
  https://proceedings.iclr.cc/paper_files/paper/2026/hash/474ada926b331d78f06d95e8913111cc-Abstract-Conference.html
- https://huggingface.co/Qwen/Qwen3-0.6B — declared Apache-2.0.

Public declarations verified 2026-12-11, not a complete rights audit.
Pin exact commits, model revisions, tokenizer, projector weights, dependencies,
notices and dataset rights before adoption. No third-party code or weights
copied into this branch. The available isolated environment has PyTorch but
no Transformers package or default Hugging Face hub cache; no approved
pretrained model was identified. Native LLM handoff remains untested.

## Release gates

1. Complete #666 regression and review gates without bypass.
2. Check in reproducible robustness harness and independent evaluation
   specification; freeze acceptance criteria before independent tests.
3. Qualify same-model latent transfer, then cross-model projectors, against
   single-model, text, JSON, binary where appropriate, and negative controls.
   Measure end-to-end latency, accuracy, bytes, memory, and actual cost.
4. Authenticate and bind latent envelopes to model revision, layer, shape,
   dtype, byte limit, scope, expiry, session, source, receiver and replay policy.
   Reject unknown versions, nonfinite values and untrusted executable formats.
   Deterministic validation and fallback remain mandatory.
5. Only after demonstrated benefit and rights approval, qualify read-only
   synthetic adapters separately; no production execution or package extraction
   until stable contracts and independent acceptance.
6. Publish bounded evidence after qualification; do not infer deployment or
   mirror status from branch publication.
