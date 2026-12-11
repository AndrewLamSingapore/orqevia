# Neuralese: real-model graduation candidate

Status: proposed, not deployed. Historical eight-parameter classifier remains
only a regression fixture. No ABEX or DELL execution.

## Alternatives and direction

- [LatentMAS](https://github.com/Gen-Verse/LatentMAS) (Apache-2.0):
  actual model hidden-state reasoning; preferred research reproduction.
- [C2C](https://github.com/thu-nics/C2C) (Apache-2.0):
  learned heterogeneous KV-cache projection; separate model-pair qualification.
- [Agent Vector Protocol](https://github.com/VectorArc/avp-python) (Apache-2.0):
  candidate transport, subject to dependency, provenance and security audit.
- JSON is the authoritative inspectable fallback; no neural output authorizes
  an action. Repository peers currently exchange synthetic fixtures, not LLM state.

## First executable real-model gate

The new script transfers real attention K/V tensors between two independently
loaded instances of an approved Qwen2.5-0.5B-Instruct checkpoint. Receiver
sees its own question plus the cache, not sender text. It compares against
identical prefix tokens, counterfactual cache and no-message controls.
It reports accuracy, agreement, timing and actual tensor bytes. This is
same-model prefix-state reuse, not independent latent reasoning, network
transport or a reproduction of LatentMAS or C2C. The synthetic facts are
not a domain competency benchmark. A negative result blocks promotion.

Run standard-library preflight tests:
    python -m unittest discover -s tests -p test_neuralese_real_model.py -v

On explicitly approved isolated CPU compute only, provision a reviewed,
immutable single-safetensors snapshot of Qwen/Qwen2.5-0.5B-Instruct (Apache-2.0).
Audit and lock PyTorch and Transformers (the cache API target is 4.51.3)
before provisioning. Calculate and independently approve the snapshot
digest using digest_snapshot; this binds files but does not authenticate
their origin. Record upstream revision and dependency lock separately.
No automatic downloads, paid compute, cloud inference or production routing.

    ORQEVIA_NEURALESE_ISOLATED=1 python -m scripts.qualify_neuralese_real_model --snapshot /approved/model --snapshot-sha256 APPROVED_DIGEST --seed 42 --count 16

Repeat on independently selected seeds; measure whole-pipeline performance,
network bytes including authentication, memory, cache corruption controls and
task-specific correctness. Compare with single-model and text/JSON systems.
Publish aggregate metrics and limitations only, never raw latent states.

## Graduation gates

1. Reproduce real-model prefix transfer and repeat with independent seeds.
2. Audit and reproduce upstream LatentMAS on independent isolated compute.
3. Qualify heterogeneous C2C pairs and benchmark AVP transport, including
   authentication, compatibility, replay, bounded tensor deserialization,
   privacy and semantic integrity. Raw state can encode sensitive inputs.
4. Integrate opt-in read-only adapters in ORQEVIA; qualify each of the nine
   existing repository peers against versioned contracts and JSON fallback.
5. Production eligibility requires external review, domain acceptance,
   rollback, telemetry, dependency/model licensing and verified benefit.

No service readiness, cross-model operation or measured performance is claimed
by adding this candidate. Existing execution and domain authority stay intact.
