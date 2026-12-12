"""Bounded synthetic model evaluation through the existing local gateway.

Default mode is a simulated response fixture. Live mode is an explicit,
isolated-host qualification, never a production route or an automatic fallback.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import secrets
import tempfile
import time
from pathlib import Path

from scripts.qualify_cognitive_advisory import evaluate_fixture_cases, prepare, review

STAGE = "synthetic_cognitive_benchmark"
MAX_CASES = 12


def cases(seed, count):
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError("invalid seed")
    if type(count) is not int or not 1 <= count <= MAX_CASES:
        raise ValueError("invalid case count")
    rng = random.Random(seed)
    # Rotate across boundary families before drawing random cases. This avoids
    # small uniform samples dominated by one-batch answers.
    unit = rng.randint(3, 1000)
    batches = rng.randint(2, 90)
    structured = [
        (unit * batches, unit),
        (unit * batches + 1, unit),
        (unit * batches - 1, unit),
        (unit - 1, unit),
        (100000, 1),
        (1, 100000),
    ]
    return (structured + [(rng.randint(1, 100000), rng.randint(1, 100000)) for _ in range(count)])[:count]


def case_family(q, u):
    if u == 1:
        return "unit_capacity"
    if q < u:
        return "under_capacity"
    if q % u == 0:
        return "exact_multiple"
    if q % u == 1:
        return "one_over_multiple"
    if q % u == u - 1:
        return "one_under_multiple"
    return "nonexact_multiple"


def expected(q, u):
    quotient, remainder = divmod(q, u)
    batches = quotient + bool(remainder)
    return {"quantity": q, "units_per_batch": u, "batches": batches, "unused_capacity": batches * u - q}


def prompt(request):
    return (
        "Synthetic arithmetic evaluation only. Calculate the minimum number of whole batches "
        "needed to cover quantity, and unused capacity. Return one JSON object, no markdown. "
        "Use exactly schema, request_sha256, evidence_sha256, decision, result, confidence. "
        "Copy schema and both digests exactly from the request. For PROPOSE, result must contain "
        "integer quantity, units_per_batch, batches, unused_capacity; confidence is a number in [0,1]. "
        "If uncertain, use ABSTAIN with null result and confidence. No actions or external tools. "
        "Request: " + json.dumps(request, sort_keys=True, separators=(",", ":"))
    )


def fixture(request):
    return json.dumps(
        {
            "schema": request["schema"],
            "request_sha256": request["request_sha256"],
            "evidence_sha256": request["evidence_sha256"],
            "decision": "PROPOSE",
            "result": expected(request["quantity"], request["units_per_batch"]),
            "confidence": 0.75,
        }
    )


def score(generator, seed, count):
    rows = []
    metrics = []
    dataset = cases(seed, count)
    dataset_sha256 = hashlib.sha256(
        json.dumps(dataset, separators=(",", ":")).encode("ascii")
    ).hexdigest()
    for index, (q, u) in enumerate(dataset):
        challenge, request = prepare(str(q), str(u))
        started = time.perf_counter()
        try:
            response = generator(request)
            wire = response.encode("utf-8") if type(response) is str else b""
        except (OSError, RuntimeError, ValueError, TypeError, UnicodeError):
            wire = b""
        generation_ms = round((time.perf_counter() - started) * 1000, 3)
        verdict = review(challenge, wire)
        correct = False
        if verdict["status"] in {"CONSTRAINT_CONSISTENT", "CONSTRAINT_REJECTED"}:
            candidate = json.loads(wire)["result"]
            reference = expected(q, u)
            correct = (
                type(candidate) is dict
                and set(candidate) == set(reference)
                and all(type(candidate[k]) is int and candidate[k] == v for k, v in reference.items())
            )
        metrics.append((verdict, correct))
        rows.append({
            "case": index, "quantity": q, "units": u, "family": case_family(q, u),
            "verdict": verdict, "correct": correct, "generation_ms": generation_ms,
            "response_sha256": hashlib.sha256(wire).hexdigest(),
        })
    groups = {}
    for row in rows:
        group = groups.setdefault(row["family"], {"total": 0, "correct": 0, "accepted": 0})
        group["total"] += 1
        group["correct"] += int(row["correct"])
        group["accepted"] += int(row["verdict"]["status"] == "CONSTRAINT_CONSISTENT")
    return {
        "seed": seed,
        "dataset_schema": "capacity-stratified-v2",
        "dataset_sha256": dataset_sha256,
        "rows": rows,
        "by_family": groups,
        "fixture_metrics": evaluate_fixture_cases(metrics),
        "independent_external_dataset": False,
        "production_qualified": False,
    }


def run_live(seed, count):
    # Refuse before importing or constructing the model gateway unless the
    # isolated operator has explicitly configured the independent local profile.
    if (
        os.getenv("ORQEVIA_LOCAL_ONLY") != "1"
        or os.getenv("ORQEVIA_INDEPENDENT_AI") != "1"
        or os.getenv("ORQEVIA_CHINA_CLOUD", "0") != "0"
        or os.getenv("ORQEVIA_BENCHMARK_ISOLATED_HOST") != "1"
    ):
        raise PermissionError("Explicit isolated local qualification required")
    from app.compute_ledger import ComputeLedger
    from app.compute_profile import generation_options, load_compute_profile, verify_runtime_identity
    from app.local_inference_policy import validate_local_runtime
    from app.model_gateway import ModelGateway
    from app.settings import PrimeSettings

    settings = PrimeSettings.from_env()
    if settings.ollama_base_url != "http://127.0.0.1:11434":
        raise PermissionError("Qualification requires literal loopback Ollama")
    validate_local_runtime(settings.ollama_base_url, settings.required_models)
    profile = load_compute_profile()
    if (
        not profile
        or settings.fast_model not in profile["models"]
        or settings.context_tokens > min(profile["context_tokens"], 8192)
        or settings.max_output_tokens > min(profile["output_limit"], 512)
        or generation_options()
    ):
        raise PermissionError("Measured model and bounded generation configuration required")
    verify_runtime_identity(profile, settings.ollama_base_url)
    with tempfile.TemporaryDirectory(prefix="orqevia-model-qualification-") as directory:
        ledger = ComputeLedger(str(Path(directory) / "compute.sqlite3"))
        gateway = ModelGateway(ledger=ledger, settings=settings)

        def generate(request):
            result = gateway.local(prompt=prompt(request), stage=STAGE, timeout=30)
            if result.provider != "ollama" or result.model != settings.fast_model:
                raise ValueError("Unexpected model identity")
            return result.text

        result = score(generate, seed, count)
        events = ledger.recent(limit=MAX_CASES)
        result["compute"] = [
            {key: row[key] for key in ("provider", "model", "latency_ms", "input_units", "output_units", "success")}
            for row in events
        ]
        result["mode"] = "LOCAL_MODEL_ATTEMPTED"
        result["model_digest"] = profile["models"][settings.fast_model]["digest"]
        result["runtime_version"] = profile["runtime_version"]
        result["model_calls_recorded"] = len(events)
        result["model_successes_recorded"] = sum(row["success"] for row in events)
        # The shared metric function is fixture-labelled; never promote it to
        # established calibration or production competency.
        result["metrics_scope"] = "BOUNDED_SYNTHETIC_LOCAL_MODEL_CASES"
        result["fixture_metrics"]["model_invoked"] = bool(events)
        result["fixture_metrics"]["scope"] = result["metrics_scope"]
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--count", type=int, default=4)
    parser.add_argument("--live-local", action="store_true")
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else secrets.randbits(64)
    cases(seed, args.count)
    if args.live_local:
        result = run_live(seed, args.count)
    else:
        result = score(fixture, seed, args.count)
        result["mode"] = "SIMULATED_FIXTURE"
    result["production_qualified"] = False
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
