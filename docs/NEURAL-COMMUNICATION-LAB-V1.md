# Cognitive Fabric — neural communication laboratory v1

2026-12-11 | Offline research candidate; not production, not LLM Neuralese.

ABEX and DELL are parked. No host inspection, external model, model download,
paid inference, runtime route, dependency installation or new coordinator.
No changes to domain authority, credentials, product deployments or licensing.

## Method

An original eight-parameter classifier learns a two-unit tanh sender and a
receiver that combines the sender's two float32 activations with its own
synthetic capacity. The sender observes quantity only. The receiver observes
capacity and the payload, not the original quantity in latent modes. Training
uses 768 distinct pairs with 24 capacity values; evaluation uses all 256 pairs
with the remaining eight capacities. Both partitions use quantities 1–32.
The seed and holdout are fixed; this is a known development holdout, not an
independent blind test. Joint supervised training is not independent LLM
interoperability. The experiment models a simplified capacity predicate,
not the owning Maxwell calculation or live operational records.

Seven conditions: capacity-only heuristic, exact decimal text, exact compact
JSON, learned activation transfer, opposite-label counterfactual quantity
encoded using the same sender, zero activations and uniform random activations.
All use identical holdout cases. Text/JSON are deterministic comparison
baselines, not LLM agent baselines. Payload bytes exclude framing/transport;
receiver-only timing excludes training, encoding and network, and must not
be presented as an end-to-end speedup. The model digest fingerprints the
in-memory parameters in a particular run; floating-point differences across
platforms are possible. No persistent weights are created.

Run from repository root:

    python -m scripts.neural_communication_lab
    python -m unittest discover -s tests -p test_neural_communication_lab.py -v

## Scope and prospective contracts

The lab checks exact binary shape, finite bounded activations and input range.
It has no network receiver, authentication, signature or replay store.
Before any real adapter: bind model/revision/tokenizer, layer, dtype, shape,
encoding, maximum bytes, digest, session, source and recipient, task, scope,
expiry and replay policy to the existing authorization boundary. Fail closed
on mismatches and unknown versions. Do not serialize executable objects or
send opaque payloads to external providers. Never infer permissions, truth,
or absence of sensitive content from a digest or a human-readable summary.
Use deterministic validation and text/JSON fallback.

## Remaining milestones

1. Independent unseen synthetic holdout and repeated-seed uncertainty.
2. Source/rights audit of research implementations and exact model weights.
3. In an independently approved compute environment, compare single LLM,
   text-agent, JSON-agent and compatible latent handoffs against negative
   controls. Measure end-to-end latency, bytes, memory, accuracy and costs.
4. Pin the Maxwell owning deterministic implementation and build an opt-in
   read-only synthetic adapter; qualify Portal separately.
5. Extract into lam-intelligence only after demonstrated benefit, interface
   stability, rights and independent qualification.
6. Publish bounded findings; no production integration or commercial
   readiness claims based on this toy experiment.

A negative efficiency result is valuable evidence. Deterministic computation
remains preferred when it solves the task. See COGNITIVE-FABRIC-PHASE-1.md.
