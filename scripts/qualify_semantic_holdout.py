"""Bounded split-manifest semantic qualification; no authority or certification."""

import argparse
import hashlib
import json
import math
import os
import statistics
from pathlib import Path

from app.semantic_entailment import FILES, LABELS, MODEL, REVISION, EntailmentEngine

SCHEMA = "orqevia.semantic.holdout.v1"
RELATIONS = tuple(LABELS.values())
MAX_CASES = 100
MAX_BYTES = 2_000_000


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"nonfinite JSON constant: {value}")


def decode(raw, expected_sha):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES or sha(raw) != expected_sha:
        raise ValueError("manifest digest or size mismatch")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)


def read_manifest(path):
    """Bound allocation before parsing an operator-supplied manifest."""
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("manifest size mismatch")
    return raw


def inputs(raw, expected_sha):
    rows = decode(raw, expected_sha)
    if type(rows) is not list or not 1 <= len(rows) <= MAX_CASES:
        raise ValueError("case budget")
    seen = set()
    seen_pairs = set()
    for row in rows:
        if type(row) is not dict or set(row) != {"id", "premise", "claim"}:
            raise ValueError("input fields")
        for key, limit in (("id", 128), ("premise", 5000), ("claim", 2000)):
            if type(row[key]) is not str or not 1 <= len(row[key].strip()) <= limit or len(row[key]) > limit:
                raise ValueError("invalid input")
        if row["id"] in seen:
            raise ValueError("duplicate case")
        seen.add(row["id"])
        pair = (row["premise"], row["claim"])
        if pair in seen_pairs:
            raise ValueError("duplicate premise and claim")
        seen_pairs.add(pair)
    return rows


def bind(row, observation):
    required = {
        "protocol",
        "model",
        "revision",
        "model_sha256",
        "premise_sha256",
        "claim_sha256",
        "formal_proof",
        "source_authenticity_verified",
        "may_persist_as_verified_fact",
        "grants_execution_authority",
        "uncalibrated_model_scores",
        "elapsed_seconds",
        "relation",
        "assessment",
    }
    if type(observation) is not dict or not required <= set(observation):
        raise ValueError("invalid observation")
    if (
        observation["protocol"] != "orqevia.semantic.v1"
        or observation["model"] != MODEL
        or observation["revision"] != REVISION
        or observation["model_sha256"] != FILES["model.onnx"]
        or observation["premise_sha256"] != sha(row["premise"].encode())
        or observation["claim_sha256"] != sha(row["claim"].encode())
    ):
        raise ValueError("model or input identity mismatch")
    flags = (
        "formal_proof",
        "source_authenticity_verified",
        "may_persist_as_verified_fact",
        "grants_execution_authority",
    )
    for key in flags:
        if observation[key] is not False:
            raise ValueError("authority boundary mismatch")
    scores = observation["uncalibrated_model_scores"]
    if type(scores) is not dict or set(scores) != set(RELATIONS):
        raise ValueError("invalid score fields")
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in scores.values()):
        raise ValueError("invalid score")
    if abs(sum(scores.values()) - 1) > 0.000002:
        raise ValueError("invalid score sum")
    elapsed = observation["elapsed_seconds"]
    if type(elapsed) not in (float, int) or not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("invalid elapsed time")
    order = sorted(RELATIONS, key=lambda label: scores[label], reverse=True)
    top = observation["relation"]
    if type(top) is not str or top not in scores or scores[order[0]] - scores[top] > 0.000001:
        raise ValueError("top label mismatch")
    margin = scores[top] - max(scores[label] for label in RELATIONS if label != top)
    # Rounded boundary values are treated conservatively, not as exact logits.
    assessment = top.upper() if scores[top] > 0.800001 and margin > 0.150001 else "UNCERTAIN"
    supplied = observation["assessment"]
    near_boundary = (
        scores[top] >= 0.799999
        and margin >= 0.149999
        and (abs(scores[top] - 0.8) <= 0.000001 or abs(margin - 0.15) <= 0.000001)
    )
    if supplied != assessment and not (near_boundary and supplied in ("UNCERTAIN", top.upper())):
        raise ValueError("assessment mismatch")
    return top, assessment, scores, elapsed


def observe(raw, expected_sha):
    if os.getenv("ORQEVIA_BENCHMARK_ISOLATED_HOST") != "1":
        raise PermissionError("explicit isolated qualification host required")
    rows = inputs(raw, expected_sha)
    engine = EntailmentEngine()
    observations = []
    for row in rows:
        result = engine.assess(row["premise"], row["claim"])
        bind(row, result)
        observations.append({"id": row["id"], "observation": result})
    return {"schema": SCHEMA, "input_sha256": expected_sha, "observations": observations}


def score(raw, input_sha, label_raw, label_sha, observation_raw, observation_sha):
    rows = inputs(raw, input_sha)
    labels = decode(label_raw, label_sha)
    if type(labels) is not dict or set(labels) != {row["id"] for row in rows}:
        raise ValueError("label scope mismatch")
    if any(type(v) is not str or v not in RELATIONS for v in labels.values()):
        raise ValueError("invalid expected label")
    bundle = decode(observation_raw, observation_sha)
    if type(bundle) is not dict or set(bundle) != {"schema", "input_sha256", "observations"}:
        raise ValueError("observation fields")
    if bundle["schema"] != SCHEMA or bundle["input_sha256"] != input_sha:
        raise ValueError("observation scope mismatch")
    observed = bundle["observations"]
    if type(observed) is not list or len(observed) != len(rows):
        raise ValueError("observation count mismatch")
    confusion = {label: dict.fromkeys(RELATIONS, 0) for label in RELATIONS}
    details = []
    latencies = []
    for row, item in zip(rows, observed, strict=True):
        if type(item) is not dict or set(item) != {"id", "observation"} or item["id"] != row["id"]:
            raise ValueError("observation identity mismatch")
        relation, assessment, scores, elapsed = bind(row, item["observation"])
        expected = labels[row["id"]]
        confusion[expected][relation] += 1
        latencies.append(elapsed)
        details.append(
            {
                "id": row["id"],
                "expected": expected,
                "relation": relation,
                "assessment": assessment,
                "scores": scores,
                "elapsed_seconds": elapsed,
            }
        )
    correct = sum(row["expected"] == row["relation"] for row in details)
    decided = sum(row["assessment"] != "UNCERTAIN" for row in details)
    decided_correct = sum(row["assessment"] == row["expected"].upper() for row in details)
    false_entailments = [
        row["id"] for row in details if row["assessment"] == "ENTAILMENT" and row["expected"] != "entailment"
    ]
    false_contradictions = [
        row["id"] for row in details if row["assessment"] == "CONTRADICTION" and row["expected"] != "contradiction"
    ]
    by_class = {}
    for label in RELATIONS:
        group = [row for row in details if row["expected"] == label]
        by_class[label] = {
            "count": len(group),
            "top_correct": sum(row["relation"] == label for row in group),
            "decided": sum(row["assessment"] != "UNCERTAIN" for row in group),
            "decided_correct": sum(row["assessment"] == label.upper() for row in group),
        }
    return {
        "schema": SCHEMA,
        "input_sha256": input_sha,
        "label_sha256": label_sha,
        "observation_sha256": observation_sha,
        "count": len(rows),
        "top_correct": correct,
        "decided": decided,
        "decided_correct": decided_correct,
        "false_confident_entailments": false_entailments,
        "false_confident_contradictions": false_contradictions,
        "confusion": confusion,
        "by_class": by_class,
        "median_seconds": statistics.median(latencies),
        "cases": details,
        "runtime_authenticity_verified": False,
        "external_custody_verified": False,
        "library_publication_authorized": False,
        "production_qualified": False,
        "action_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for mode in ("observe", "score"):
        command = commands.add_parser(mode)
        command.add_argument("inputs", type=Path)
        command.add_argument("input_sha")
        if mode == "score":
            command.add_argument("labels", type=Path)
            command.add_argument("label_sha")
            command.add_argument("observations", type=Path)
            command.add_argument("observation_sha")
    args = parser.parse_args()
    raw = read_manifest(args.inputs)
    if args.command == "observe":
        result = observe(raw, args.input_sha)
    else:
        result = score(
            raw,
            args.input_sha,
            read_manifest(args.labels),
            args.label_sha,
            read_manifest(args.observations),
            args.observation_sha,
        )
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
