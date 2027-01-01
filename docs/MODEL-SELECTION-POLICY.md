# Owner model-selection supersession - 28 October 2026

This specializes the canonical [Intelligent Efficiency Doctrine](INTELLIGENT_EFFICIENCY_DOCTRINE.md).

This is the current selection policy. It supersedes earlier instructions to
always use Gemma 3 12B, always use the largest model, exclude alternatives by
name, or require one provider for all ORQEVIA work. Historical receipts and
archived instructions retain their original bytes and dates.

No model or provider has exclusive inference authority. Existing models and
adapters are reusable choices. Selection follows task capability, authorization,
quality checks, measured resource use, context needs and availability.

1. Use deterministic code, structured queries and authorized validated results
   when they fully satisfy the task.
2. Use the configured lightweight model for narrow tasks after representative
   correctness checks. Gemma 3 1B is an installed candidate, not a universal rule.
3. Use a qualified deep model for complex reasoning. Gemma 3 12B remains available
   and must not be silently replaced when a task needs its measured capability.
4. Use embedding models for embeddings. Do not generate prose to calculate a
   hash, check a schema or report ordinary service readiness.
5. Other compatible local or cloud models may be qualified. No new installation,
   download, external disclosure or paid call is implied by this policy.

Prefer local qualified open-weight models when deterministic execution is
insufficient. Evaluate on representative supported hardware and real tasks,
including accessibility, quality, latency, memory, energy and cost per accepted
outcome. Verify each model's exact license, redistribution terms, provenance
and weight digest; downloadable weights alone do not establish open-source
status or commercial-use rights. Preserve the free MIT core and model-free
operation; a hosted or proprietary model is optional and requires explicit
authorization and demonstrated benefit. No automatic fallback to a paid
provider or transfer of sensitive content.

Preserve model identity, digest, prompt/configuration and quality evidence in
receipts. Keep comparison and acceptance runs consistent; qualify a changed
model without rewriting historical results. Independent verification must remain
independent. An unavailable qualified model does not justify an untested downgrade.

The existing fast/deep/evaluator/embedding roles are configurable responsibilities,
not exclusive vendor or model requirements. Preserve credentials, TLS, access
controls, data residency and spending safeguards.

Current runtime still configures 1B as fast and 12B as deep/evaluator. Source
changes and qualification tests do not establish deployment. The Owner's durable
background pause stays in effect until an explicit authorized resume.

## Financial evidence and provider safety

The retained queue monetary fields are compatibility and budget-control
records, not billing statements. In particular, `daily_spend_usd` is the
completed-job admission-accounting total, including reservation estimates
when settlement is unknown. It does not establish total charges, actual invoices,
or costs for every retry. Provider usage multiplied by catalog rates is an
estimate, not an observed payment. Missing or invalid reported charges remain
unknown; an undispatched cancellation may record zero. Do not remove historic
receipts or claim savings from absent telemetry. Provider authorization,
classification, reservation and concurrency checks remain independent of price;
a zero or unknown price is not permission to execute. No paid inference is
authorized during the operational pause.

## Experimental cost evidence (12 December 2026)

The [research evidence archive](../research/evidence/README.md) records a
controlled explicit-attribute comparison (#711): input-layer shortcuts preserve
fixture accuracy but deterministic packed labels remain faster at equal payload.
Native contextual readout (#712) failed its qualification gates. These results
support existing deterministic-first selection, not production promotion of
research models. Keep the existing `app/routing_policy.py` and
`app/capability_router.py` decision boundaries; any new route requires measured
capability, comparable end-to-end cost, authorization and independent verification.
