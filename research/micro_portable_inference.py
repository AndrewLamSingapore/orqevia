"""Portable synthetic 119-parameter classifier; stdlib-only inference subprocess."""

import hashlib
import importlib.util
import json
import math
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace


def package_digest(package):
    body = {key: value for key, value in package.items() if key != "package_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def validate_package(package):
    # This digest binds the complete local research package, not signer identity.
    if not isinstance(package, dict) or package.get("codec") not in ("fp32", "int8"):
        raise ValueError("invalid portable package")
    required = {"vocab", "labels", "threshold", "codec", "weights", "sha256", "package_sha256"}
    if package["codec"] == "int8":
        required.add("scale")
    if set(package) != required:
        raise ValueError("unexpected portable package fields")
    vocab, labels = package["vocab"], package["labels"]
    if (not isinstance(vocab, dict) or len(vocab) != 24 or "@candidate" not in vocab
            or any(not isinstance(k, str) or not re.fullmatch(r"(?:@candidate|[a-z]{1,32})", k)
                   or type(v) is not int for k, v in vocab.items())
            or set(vocab.values()) != set(range(24))):
        raise ValueError("invalid portable vocabulary")
    if (not isinstance(labels, (list, tuple)) or len(labels) != 16
            or any(not isinstance(label, str) or not re.fullmatch(r"[a-z]{1,32}", label) for label in labels)
            or len(set(labels)) != 16 or set(labels).intersection(vocab)):
        raise ValueError("invalid portable labels")
    cutoff = package["threshold"]
    if not finite_number(cutoff) or not 0 < cutoff <= 1:
        raise ValueError("invalid portable threshold")
    if package["codec"] == "int8" and (not finite_number(package["scale"]) or not 0 < package["scale"] <= 1e6):
        raise ValueError("invalid portable scale")
    size = 476 if package["codec"] == "fp32" else 119
    if (not isinstance(package["weights"], str) or len(package["weights"]) != size * 2
            or not re.fullmatch(r"[0-9a-f]+", package["weights"])):
        raise ValueError("invalid portable weight encoding")
    for name in ("sha256", "package_sha256"):
        if not isinstance(package[name], str) or not re.fullmatch(r"[0-9a-f]{64}", package[name]):
            raise ValueError("invalid portable digest")
    if package_digest(package) != package["package_sha256"]:
        raise ValueError("portable package metadata digest mismatch")


def decode(package):
    validate_package(package)
    values = bytes.fromhex(package["weights"])
    if hashlib.sha256(values).hexdigest() != package["sha256"]:
        raise ValueError("weight digest mismatch")
    size = len(package["vocab"]) + 1
    counts = (4 * size, 4, 12, 3)
    if sum(counts) != 119 or package["codec"] not in ("fp32", "int8"):
        raise ValueError("unexpected architecture")
    if package["codec"] == "fp32":
        weights = struct.unpack("<119f", values)
    else:
        scale = package["scale"]
        if not math.isfinite(scale) or scale <= 0:
            raise ValueError("invalid quantization scale")
        weights = tuple(v * scale for v in struct.unpack("<119b", values))
    if not all(math.isfinite(v) for v in weights):
        raise ValueError("nonfinite weights")
    a, b, c, d = counts
    first = weights[:a]
    bias = weights[a : a + b]
    second = weights[a + b : a + b + c]
    out_bias = weights[-d:]
    vocab = package["vocab"]
    labels = set(package["labels"])
    cutoff = package["threshold"]

    def predict(text):
        if not isinstance(text, str) or len(text) > 256:
            return 2
        words = ["@candidate" if word in labels else word for word in re.findall(r"[a-z]+", text.lower())]
        ids = [vocab.get(word, size - 1) for word in words]
        hidden = [math.tanh(bias[i] + sum(first[i * size + j] for j in ids)) for i in range(4)]
        logits = [out_bias[i] + sum(second[4 * i + j] * hidden[j] for j in range(4)) for i in range(3)]
        winner = max(range(3), key=logits.__getitem__)
        confidence = 1.0 / sum(math.exp(v - logits[winner]) for v in logits)
        return winner if confidence >= cutoff else 2

    return predict


def choose(roles):
    return roles.index(0) if sorted(roles) == [0, 1] else -1


def load_ood():
    spec = importlib.util.spec_from_file_location("ood", Path(__file__).with_name("micro_ood_abstention.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("missing OOD qualification module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_package_rejections(package):
    from copy import deepcopy

    cases = []
    altered = deepcopy(package)
    altered["threshold"] = 0.51 if package["threshold"] != 0.51 else 0.52
    cases.append(altered)
    for name, value in (("threshold", True), ("threshold", 1.5), ("labels", ["red"] * 16),
                        ("vocab", {"@candidate": -1}), ("weights", "00"), ("unexpected", True)):
        altered = deepcopy(package)
        altered[name] = value
        altered["package_sha256"] = package_digest(altered)
        cases.append(altered)
    altered = deepcopy(package)
    altered["weights"] = ("00" if package["weights"][:2] != "00" else "01") + package["weights"][2:]
    altered["package_sha256"] = package_digest(altered)
    cases.append(altered)
    for altered in cases:
        try:
            decode(altered)
        except ValueError:
            continue
        raise AssertionError("unsafe portable package accepted")
    return len(cases)


def runtime(path):
    assert "torch" not in sys.modules
    request = json.loads(path.read_text(encoding="utf-8"))
    scenes = request["scenes"]
    # Grammar is generated by the pinned training source, not model weights.
    # The fixture producer is trusted only within this local research process.
    grammar = SimpleNamespace(**{key: tuple(value) for key, value in request["grammar"].items()})
    ood = load_ood()
    reports = []
    for item in request["models"]:
        for package in item["packages"]:
            raw_predict = decode(package)
            rejection_checks = check_package_rejections(package)
            def predict(text):
                if not isinstance(text, str) or len(text) > 256:
                    return 2
                return ood.guarded(grammar, raw_predict, text)
            ood_report = ood.score(request["ood_rows"], predict)
            raw_ood_report = ood.score(request["ood_rows"], raw_predict)
            assert ood_report["known_control"]["correct"] == 40
            assert all(ood_report[family]["unsupported_answered"] == 0
                       for family in ("unseen_cue", "malformed_or_outside_grammar"))
            assert predict(None) == predict("x" * 257) == 2
            expected = item["reference_roles"]
            roles = [[predict(clause) for clause in clauses] for _, clauses, _ in scenes]
            decisions = [choose(pair) for pair in roles]
            reference = [choose(pair) for pair in expected]
            correct = sum(int(value == row[2]) for value, row in zip(decisions, scenes, strict=True))
            wrong_answered = sum(
                int(value != -1 and value != row[2]) for value, row in zip(decisions, scenes, strict=True)
            )
            elapsed = []
            for _ in range(3):
                start = time.perf_counter()
                for _, clauses, _ in scenes:
                    choose([predict(clause) for clause in clauses])
                elapsed.append((time.perf_counter() - start) * 1000 / len(scenes))
            reports.append(
                {
                    "seed": item["seed"],
                    "codec": package["codec"],
                    "weight_bytes": len(bytes.fromhex(package["weights"])),
                    "json_package_bytes": len(json.dumps(package, separators=(",", ":")).encode()),
                    "clause_role_agreement": sum(
                        int(a == b)
                        for pair, ref in zip(roles, expected, strict=True)
                        for a, b in zip(pair, ref, strict=True)
                    ),
                    "decision_agreement": sum(int(a == b) for a, b in zip(decisions, reference, strict=True)),
                    "correct": correct,
                    "wrong_answered": wrong_answered,
                    "median_scene_ms": statistics.median(elapsed),
                    "weight_sha256": package["sha256"],
                    "package_sha256": package["package_sha256"],
                    "package_rejection_checks": rejection_checks,
                    "raw_ood": raw_ood_report,
                    "guarded_ood": ood_report,
                    "qualified": correct == len(scenes) and wrong_answered == 0 and roles == expected,
                }
            )
    assert "torch" not in sys.modules
    print(json.dumps({"stdlib_only": True, "reports": reports}, sort_keys=True))


def main():
    import torch

    spec = importlib.util.spec_from_file_location(
        "baseline", Path(__file__).with_name("micro_compositional_abstention.py")
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("missing baseline")
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    torch.set_num_threads(2)
    train, validation, test = (base.fixture(split) for split in ("train", "validation", "test"))
    vocab = {word: i for i, word in enumerate(sorted({w for text, _ in train for w in base.tokens(text)}))}
    scenes = base.scenes(test, 901)
    models = []
    for seed in base.SEEDS:
        snapshot = {}

        def export(model, threshold):
            weights = [v for tensor in model.parameters() for v in tensor.detach().flatten().tolist()]
            assert len(weights) == 119
            common = {"vocab": vocab, "labels": base.COLORS + base.COUNTS, "threshold": threshold}
            scale = max(abs(v) for v in weights) / 127
            packages = []
            for codec, raw in (
                ("fp32", struct.pack("<119f", *weights)),
                ("int8", struct.pack("<119b", *(round(v / scale) for v in weights))),
            ):
                package = dict(common, codec=codec, weights=raw.hex(), sha256=hashlib.sha256(raw).hexdigest())
                if codec == "int8":
                    package["scale"] = scale
                package["package_sha256"] = package_digest(package)
                packages.append(package)

            def reference(text):
                score, label = model(base.encode(text, vocab)).softmax(-1).max(0)
                return int(label) if float(score) >= threshold else 2

            with torch.inference_mode():
                snapshot["reference_roles"] = [[reference(text) for text in clauses] for _, clauses, _ in scenes]
            snapshot["packages"] = packages

        result = base.train_one(4, seed, vocab, train, validation, scenes, export=export)
        assert result["qualified"] and result["parameters"] == 119
        models.append(dict(snapshot, seed=seed, torch_median_scene_ms=result["median_scene_ms"]))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "request.json"
        grammar = {key: getattr(base, key) for key in ("COLORS", "COUNTS", "POSITIVE", "NEGATIVE", "NEUTRAL", "WRAPPERS")}
        ood_rows = load_ood().fixtures(base)
        path.write_text(json.dumps({"models": models, "scenes": scenes, "grammar": grammar, "ood_rows": ood_rows}), encoding="utf-8")
        process = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--runtime", str(path)],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        result = json.loads(process.stdout)
    assert all(report["qualified"] for report in result["reports"])
    ood = load_ood()
    timings = []
    for _ in range(3):
        start = time.perf_counter()
        for _, clauses, _ in scenes:
            choose([ood.guarded(base, base.rule, clause) for clause in clauses])
        timings.append((time.perf_counter() - start) * 1000 / len(scenes))
    baseline_ms = statistics.median(timings)
    for report in result["reports"]:
        report["faster_than_deterministic"] = report["median_scene_ms"] < baseline_ms
    print(
        json.dumps(
            {
                "scope": "guarded portable FP32 and INT8 synthetic classifier; isolated stdlib subprocess",
                "production_qualified": False,
                "stdlib_only": result["stdlib_only"],
                "cases_per_seed": len(scenes),
                "reference_torch_ms": [m["torch_median_scene_ms"] for m in models],
                "deterministic_median_scene_ms": baseline_ms,
                "reports": result["reports"],
                "all_fp32_parity_gates": all(r["qualified"] for r in result["reports"] if r["codec"] == "fp32"),
                "all_int8_parity_gates": all(r["qualified"] for r in result["reports"] if r["codec"] == "int8"),
                "limitations": "authored synthetic fixtures; no independent blind test, authenticated artifact provenance, or resident memory measurement; grammar guard is deterministic; parity does not justify deployment",
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--runtime":
        runtime(Path(sys.argv[2]))
    else:
        main()
