# Heterogeneous pretrained-state bridge: evidence and next gates

## Provenance

The adjacent JSON contains the three result records parsed from the completed
[hosted CPU run 48810396154](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48810396154)
on head `c5be44fe85324449f1e510deca7a1af373a168c3`. The original artifact ID
and reported archive digest are recorded for traceability, not asserted to
match this reformatted JSON byte-for-byte. No model weights are included.

## Interpretation

| Experiment | Result |
| --- | --- |
| V1 output head | 0/2 directions qualified |
| V2 input injection | 1/2 directions qualified |
| V3 nonlinear | 0/4 combinations qualified |
| V3 INT8 retention | 3/4 retention gates passed; accuracy remained inadequate |

V3 used shared labels, task-specific supervision and authored held-out
objects/templates. These are not externally blind tasks. Workflow success
is not scientific qualification. The V3 INT8 payload of 580 or 772 bytes
is larger than the 5–6 byte minimal text oracle. Neither latency savings
nor semantic efficiency have been demonstrated.

## Prospective acceptance protocol

Before further claims of general interoperability:

1. Retain all results, including failed experiments, exact model revisions,
   seeds, fixture definitions, code heads, package versions and run IDs.
2. Evaluate V4 using its previously committed gates. Never alter a gate
   retrospectively; new hypotheses use new fixtures and explicit versions.
3. Use an independently authored test set that the training author does not
   inspect, with a frozen protocol and multiple prespecified training seeds.
   Cluster uncertainty by semantic item/template family; repeated paraphrases
   are not independent evidence. Report confidence intervals and all runs.
4. Compare against sender-only probes, full text, a predicted minimal text
   message (not only an oracle using gold labels), and a random/shuffled
   representation. Compare total payload, accuracy, end-to-end CPU latency,
   and calibration at equivalent task scope.
5. Train a shared bridge across multiple tasks, holding out semantic
   compositions and entire task families. Include free-form receiver decoding
   beyond fixed candidate sets, with explicit abstention and error reporting.
6. For KV transfer, start with same-model cache equivalence and mismatch
   rejection. For heterogeneous architectures learn a target-specific cache
   mapping and compare next-token distribution and continuation against native
   prefills; never treat reshaping as interoperability.
7. For a third architecture, pin model revisions and license metadata and
   qualify all directed model pairs separately.
8. Before any network deployment, test versioned schema, authentication,
   message limits, persistent replay prevention, model/revision compatibility,
   key rotation and failure isolation. Keep ordinary text fallback explicit.
9. Qualify each ecosystem adapter independently. Research code and passing CI
   are not production authorization.

This is a prospective protocol, not evidence that the listed tests passed.
V4 remains tracked in PR #679; no promotion or production deployment is implied.

## December 12 follow-up receipts

[Neural research receipts](neural_research_20261212.json) preserve the actual JSON report from [same-model cross-process KV #674](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48931455871). The identical [heterogeneous numeric codebook #691](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48917127134) report is stored once in the follow-up archive below, with its artifact metadata. Both are parsed from logs, not independently verified artifact ZIP bytes.

- Same-checkpoint DistilGPT2: 10/10 fictional cases passed, all suffix top-1 equal, worst logit error 0.0001220703125, 30 metadata rejection checks. State 369,528–553,848 bytes versus 64–82 UTF-8 prefix bytes. No cross-host or bandwidth advantage established.
- Explicit eight-label number recognition: both directions passed all predeclared aggregate, template-family and quantization-retention gates. Hard 355/384 (92.45%) at 1 byte; UINT8 soft 360/384 (93.75%) at 8 bytes; FP32 soft 360/384 at 32 bytes. Lexical control 384/384. Shared labels, codebooks and framing excluded. No general latent semantic transfer or compute advantage established.

Preserve the narrower evidence independently of experimental branches. Do not activate any research runtime or add production dependencies. Require an independently authored semantic benchmark and measured cost against deterministic baselines before advancing general deployment claims.

## Consolidated follow-up results

[Twenty-four follow-up reports](heterogeneous_lm_bridge_followups.json) archive complete JSON result records with PR, exact code head, workflow run and job IDs. The record is a transcription of hosted logs, not a signature or independent verification of artifact bytes.

| Experiment | Verified qualification outcome |
| --- | --- |
| V4 receiver-aware | 0/4 receiver and 0/4 absolute compression gates |
| Native KV | 8/8 native reconstruction and mismatch-rejection cases |
| Mapped heterogeneous KV | 0/2 gates; 29/64 and 37/64 correct |
| Readout diagnostics | 2/4 sender gates; 0/4 receiver oracle and soft gates |
| Receiver codebook | 3/4 hard and soft gates; all learned oracles and retention gates |
| Explicit number extraction | Both aggregate gates and all eight family gates |
| Numerical end-to-end | Both directions, all families and retention gates; 360/384 soft |
| Compositional V1 | 0/4 joint gates; distractor joint accuracy 4/64 each direction |
| Contextual entity binding | 0/2 aggregate mode gates; only 1/8 family/mode/direction combinations qualified |
| Explicitly segmented entity retrieval | 1,152/1,152 exact-name retrieval; 0/4 full joint gates; lexical control 1,152/1,152 |
| Token-level explicit attributes | 4/4 joint gates; 1,152/1,152, matching lexical control |
| Contextual polarity | 0/4 contextual gates; grammar control 512/512 |
| Third architecture (Qwen2.5) | 4/4 UINT8 soft direction gates; 3/4 complete hard direction gates; lexical 768/768 |
| Token recognition cost | 0/2 practical advantage gates; deterministic packed labels faster at equal accuracy |
| Frozen native contextual readout | 0/2 model gates; grammar control 512/512 |
| Authenticated synthetic peer mesh | 90/90 local admission gates; 2,880 admissions, 2,880 replay rejections, 450 negative rejections |
| Independent process mesh | 90/90 directions; 2,880 admissions, 2,880 restart replay rejections, 90 wrong-key rejections |
| Loopback TLS | 8/8 gates; TLS 1.3, 32 admissions and 32 restart replay rejections |
| Mutual TLS | 7/7 gates; certificate identity binding, 32 admissions and 32 restart/reissue replay rejections |
| Certificate lifecycle | 6/6 gates; signed CRL, replacement key/session and persistent nonce continuity |

The later experiments demonstrate restricted semantic-label communication, not a shared arbitrary latent space. Conventional lexical controls are perfect for the explicit-number and compositional fixtures. Payload sizes omit codebooks, labels, framing and network overhead. [PR #694](https://github.com/AndrewLamSingapore/orqevia/pull/694) completed: full-query soft joint recovery 19/256 and 18/256; explicit-span soft recovery 192/256 and 164/256. Full-query paired recovery was zero in every family; the lexical control was perfect. Explicit span routing is a conventional hybrid, not learned entity selection. The next experiment, [PR #705](https://github.com/AndrewLamSingapore/orqevia/pull/705) ([run 48938220012](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48938220012)), isolated entity retrieval from attribute recovery. Raw token embeddings selected the correct explicitly segmented candidate in all 1,152 trials, but joint attribute recovery was 195/288 and 228/288 for llama, and 222/288 and 240/288 for GPT-2. All four full joint gates failed, including all-three-query group requirements. Lexical control was exact. Rotations repeat scenes; these are not independent observations. No autonomous binding or receiver transfer was tested. [PR #707](https://github.com/AndrewLamSingapore/orqevia/pull/707) achieved exact supervised token-level recognition on all 1,152 evaluations, matching lexical control. Both architectures selected input embeddings; no contextual or receiver transfer was established. [PR #710](https://github.com/AndrewLamSingapore/orqevia/pull/710) tested matched actual/rejected attribute contrasts: contextual-only joint recovery 82/128, 52/128 (SmolLM2), 10/128, 54/128 (DistilGPT2). All four contextual gates failed, while grammar control recovered 512/512. [PR #706](https://github.com/AndrewLamSingapore/orqevia/pull/706) added Qwen2.5: UINT8 soft results 164/192, 192/192, 181/192 and 192/192 (729/768); all four soft gates passed, but a hard-message family gate failed. Lexical control was 768/768. This is restricted numerical label communication with supervised codebooks, not general three-model semantic transfer. Full payload costs and independent external evaluation remain outstanding. No research runtime is activated and no production qualification is claimed.

## Cost-aware routing evidence

[PR #711](https://github.com/AndrewLamSingapore/orqevia/pull/711) repeated explicit-attribute fixtures: all methods achieved 192/192 per repetition. Input shortcuts were 632x and 386x faster than full native forwards, but deterministic packed labels were about 13x and 15x faster than shortcuts at identical two-byte payload. Warm local extraction timing excludes model loading, training, network and receiver execution. Both practical advantage gates failed. [PR #712](https://github.com/AndrewLamSingapore/orqevia/pull/712) found native contextual joint accuracy 55/256 and 74/256, paired accuracy 5/128 and 6/128, below fixed position controls; grammar control was exact. Do not activate these neural routes for contextual decisions. [PR #713](https://github.com/AndrewLamSingapore/orqevia/pull/713) qualified 90 ordered synthetic peer paths in one process: 2,880 admissions, 2,880 replay rejections and 450 additional rejections; 22,770/23,040 predictions repeat only 256 unique semantic cases. Deterministic prediction remained exact. No cross-host or native LLM interoperability was established.

Use the existing model-selection policy and routing modules rather than a competing router. These reports do not establish runtime routing or deployment.

## Transport qualification boundary

The archived reports from #715, #717, #718 and #721 preserve the original executed code heads and complete JSON outputs. The process mesh repeats 256 synthetic cases across 90 directions; TLS, mutual TLS and certificate lifecycle each exercise a single peer direction on one host. The certificate lifecycle experiment uses a disposable CA and independently provisioned replacement credentials at restart, not distributed revocation, hot reload or production key management. The deterministic semantic baseline remains authoritative. These reports do not establish independent cross-host operation or production deployment. Workflow success and source integration must be tracked separately.

## Micro-model negative result

[PR #724](https://github.com/AndrewLamSingapore/orqevia/pull/724) ([executed run](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48947043818)) trained three bidirectional GRU sizes, 1,188, 10,372 and 76,676 parameters, across three seeds each. Joint held-out totals across seeds were 128/1,536, 0/1,536 and 256/1,536 respectively. None qualified; none beat the strongest fixed position control. Masking all label values reduces 1,024 training rows to at most 16 distinct token sequences (eight templates times two objects), and both unseen test object names map to the same unknown token, leaving one encoded sequence per held-out template. The nominal number of rows therefore overstates linguistic diversity; matched contrasts are not independent. Parameter storage is not measured resident memory. Do not promote these models. A future test should use diverse independently authored constructions, compositional holdouts, abstention, and a comparable deterministic baseline. No runtime changes.

## Compact compositional and portable inference results

[PR #729](https://github.com/AndrewLamSingapore/orqevia/pull/729) qualifies 119- and 467-parameter nonlinear models on three seeds each, with 512/512 decisions per seed and no false accepted decisions. The 78-parameter linear model abstains on all scenes. Deterministic rules are exact and faster. There are 345/116/115 distinct train/validation/test bag features, no train-test bag overlap, and 497 unique ordered test scenes. [PR #732](https://github.com/AndrewLamSingapore/orqevia/pull/732) preserves all clause roles and decisions across three seeds and both portable codecs, with 3,072/3,072 scene decisions. FP32/INT8 raw weights are 476/119 bytes; JSON packages are 1,505/819–820 bytes. Median warm latency across seeds is approximately 104 microseconds for PyTorch, 15.3 for portable FP32, 15.1 for INT8 and 9.4 for the deterministic rule. No practical advantage over the deterministic baseline; no total resident memory measurement. Both tests use synthetic explicit segmented clauses and known cue vocabulary, repeated scenes across seeds, and no independent blind evaluation or production activation. The exact reports are archived separately from runtime changes.

## Unseen vocabulary and explicit capability boundary

[PR #734](https://github.com/AndrewLamSingapore/orqevia/pull/734) ([corrected execution](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48952418528)) passed the strict grammar guard across three seeds. Unguarded neural classifiers answered 143/192 malformed cases incorrectly (29, 60 and 54 of 64); the guard reduced this to zero, preserving 120/120 known controls and rejecting 672/672 unsupported inputs. The deterministic rule alone answered 8/64 malformed clauses incorrectly; its guarded version rejected all 64 and retained all 40 known controls. All models abstained on all unseen synonyms; neutral and abstention share a label, so the result does not establish comprehension. Synthetic repeated fixtures, original PyTorch classifier rather than portable INT8 OOD inference, no independent blind evaluation and no production activation. Exact report retained.


## Combined portable package integrity and abstention qualification

[PR #756](https://github.com/AndrewLamSingapore/orqevia/pull/756) at head
`b87300998c4f6ceaa2c1babe1a3265c14b3d56e5` produced the
[complete hosted log report](atomic_portable_guard_20261212.json)
([run 48974640786](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48974640786)).
Across three seeds and two codecs, 3,072/3,072 scene decisions matched the
reference, 240/240 known controls were correct, 1,344/1,344 unsupported inputs
were rejected by the guard, and 48/48 malformed or modified package tests
were rejected. Unguarded classifiers answered 286/384 malformed fixtures
incorrectly. These counts repeat authored cases across seeds and codecs.

Guarded deterministic median scene latency was 32.064 microseconds; the six
portable neural warm medians ranged from 39.482 to 40.710 microseconds.
None was faster. Serialized FP32 packages were 1,589 bytes; INT8 packages
were 903–904 bytes, inclusive of the new metadata digest. Raw weights
remained 476 and 119 bytes, respectively. No measured peak RSS, cold-start
cost, external blind generalization, or practical performance advantage was
established. Keep the deterministic route preferred. The digest is integrity
evidence, not an authenticated signature. This is a dated execution receipt
for the specified head, not a claim that #756 or a later head is merged.
