"""Owner-operated synthetic inventory construction mission using existing ORQEVIA capabilities.

No customer endpoint, arbitrary model code, production deployment, or certification.
Run only on an authorized operator host with the exact pinned compiler Git object.
"""

import argparse
import getpass
import json
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.studio_inventory_intelligence_canary import (
    AGENT,
    canonical,
    closed,
    observe_stage,
    request_body,
    sha,
    text_field,
    transport,
    validate_spec,
)
from scripts.studio_inventory_operator_guard import guarded_mission
from studio.orqevia_backend.package_canonical import REVISION, read_source


GOOD = 'r["quantity"] <= r["minimum"]'
FAULT = 'r["quantity"] < r["minimum"]'
ROWS = (("Below", 4, 5), ("Equal", 5, 5), ("Above", 6, 5))
METRICS = {"items": 3, "units_on_hand": 15, "low_stock": 2}
METRIC_SCHEMA = closed({name: {"type": "integer"} for name in METRICS})
REPAIR_SCHEMA = closed({"comparison": text_field(8), "reason": text_field(240)})
REVIEW_SCHEMA = closed({"accept": {"type": "boolean"}, "reason": text_field(240)})


def stage_body(agent, objective, context, schema):
    body = request_body()
    body.update(
        capability="responsibility." + agent,
        objective=objective,
        context=canonical(context).decode("ascii"),
        response_schema=schema,
        task_class="coding" if agent == "a17" else "planning",
    )
    return body


def exact_metrics(value):
    if type(value) is not dict or set(value) != set(METRICS):
        raise ValueError("unexpected metric fields")
    if any(type(v) is not int for v in value.values()) or value != METRICS:
        raise ValueError("independent metric calculation disagrees with oracle")
    return value


def decision(value, key, accepted):
    if (
        type(value) is not dict
        or set(value) != {key, "reason"}
        or type(value[key]) is not type(accepted)
        or value[key] != accepted
        or not isinstance(value["reason"], str)
        or not 1 <= len(value["reason"].strip()) <= 240
    ):
        raise ValueError("proposal or review not accepted")
    return value


def compile_inventory(checkout, spec, root):
    # Only the original repository's hash-verified compiler is executable.
    compiler_source = read_source(checkout, "app/scaffolding.py")
    compiler_path = root / "compiler.py"
    compiler_path.write_bytes(compiler_source)
    compiler = runpy.run_path(str(compiler_path))
    artifact = compiler["generate_inventory_project"](spec)
    if set(artifact.files) != {"inventory.py", "config/app.json", "README.md"}:
        raise ValueError("unexpected compiler output")
    target = root / "candidate"
    for name, content in artifact.files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))
    return target


def mission(call, checkout):
    receipt = {
        "classification": "OWNER_SYNTHETIC_INVENTORY_MISSION_NOT_CERTIFICATION",
        "compiler_revision": REVISION,
        "stages": [],
        "state": "INCOMPLETE",
    }
    phase = "compiler_preflight"

    def stage(agent, body, validator):
        event, value = observe_stage(call, body, agent, validator)
        if any(
            event["job_id"] == prior["job_id"] or event["task_id"] == prior["task_id"] for prior in receipt["stages"]
        ):
            raise ValueError("duplicate stage identity")
        receipt["stages"].append(event)
        if value is None:
            raise ValueError("stage incomplete")
        return value

    try:
        # Verify compiler availability before dispatch; never fetch at runtime.
        read_source(checkout, "app/scaffolding.py")
        phase = "requirements"
        spec = stage(AGENT, request_body(), validate_spec)
        with tempfile.TemporaryDirectory(prefix="oq-inventory-mission-") as directory:
            phase = "construction"
            target = compile_inventory(checkout, spec, Path(directory))
            source = target / "inventory.py"
            config = target / "config/app.json"
            data = target / "inventory.json"

            def invoke(*args, code=0):
                result = subprocess.run(
                    [sys.executable, "-I", "-B", str(source), "--data", str(data), *args],
                    cwd=target,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=10,
                )
                if result.returncode != code:
                    raise ValueError("unexpected executable exit status")
                return json.loads(result.stdout) if code == 0 else None

            for name, quantity, minimum in ROWS:
                invoke("add", name, str(quantity), str(minimum))
            baseline = invoke("metrics")
            exact_metrics(baseline)
            original = source.read_text(encoding="utf-8")
            before = sha(source.read_bytes())
            data_hash = sha(data.read_bytes())
            config_hash = sha(config.read_bytes())
            if original.count(GOOD) != 1 or FAULT in original:
                raise ValueError("unexpected pinned source shape")
            source.write_bytes(original.replace(GOOD, FAULT, 1).encode("utf-8"))
            fault_hash = sha(source.read_bytes())
            observed = invoke("metrics")
            if observed == baseline or fault_hash == before:
                raise ValueError("fault was not observed")
            receipt["construction"] = {
                "baseline_metrics": baseline,
                "observed_fault_metrics": observed,
                "baseline_sha256": before,
                "fault_sha256": fault_hash,
                "spec_sha256": sha(canonical(spec)),
            }

            phase = "functional_testing"
            expected = stage(
                "a18",
                stage_body(
                    "a18",
                    "Independently calculate inventory metrics from these synthetic rows. "
                    "Low stock includes quantities at or below the minimum. Return only the three integer metrics.",
                    {"rows": ROWS, "fields": ["name", "quantity", "minimum"]},
                    METRIC_SCHEMA,
                ),
                exact_metrics,
            )
            phase = "diagnosis"
            proposal = stage(
                "a17",
                stage_body(
                    "a17",
                    "Diagnose why the generated low-stock metric disagrees with the functional test. "
                    "Choose the single Python comparison operator that fixes the predicate, and briefly explain. "
                    "Return only comparison and reason; do not supply code or commands.",
                    {"rows": ROWS, "expected": expected, "observed": observed, "predicate": FAULT},
                    REPAIR_SCHEMA,
                ),
                lambda value: decision(value, "comparison", "<="),
            )
            phase = "bounded_repair"
            # The accepted proposal is mapped to one allowlisted operation. No model text is executed.
            if proposal["comparison"] != "<=" or source.read_bytes() != original.replace(GOOD, FAULT, 1).encode(
                "utf-8"
            ):
                raise ValueError("repair precondition changed")
            source.write_bytes(original.encode("utf-8"))
            repaired = sha(source.read_bytes())
            after = invoke("metrics")
            exact_metrics(after)
            invoke("add", "Invalid", "-1", "5", code=2)
            if (
                repaired != before
                or sha(data.read_bytes()) != data_hash
                or sha(config.read_bytes()) != config_hash
                or invoke("metrics") != expected
            ):
                raise ValueError("repair or data integrity check failed")
            receipt["repair"] = {
                "attempts": 1,
                "repaired_sha256": repaired,
                "retest_metrics": after,
                "negative_input_rejected": True,
                "data_unchanged": True,
                "config_unchanged": True,
            }
            phase = "independent_review"
            stage(
                "a26",
                stage_body(
                    "a26",
                    "Independently review these synthetic construction and repair observations against the "
                    "inventory contract. Accept only if metrics are correct, the defect was detected, the original "
                    "source was restored, and data and config stayed unchanged. Return accept and reason.",
                    {"rows": ROWS, "construction": receipt["construction"], "repair": receipt["repair"]},
                    REVIEW_SCHEMA,
                ),
                lambda value: decision(value, "accept", True),
            )
            receipt["state"] = "BOUNDED_MISSION_OBSERVED"
    except Exception:
        # Do not echo credentials, raw prompts, model text, or transport errors.
        receipt["reason"] = phase + "_incomplete_or_rejected"
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--compiler-checkout", type=Path, default=Path("."))
    parser.add_argument("--mission-id", required=True, help="unique operator-assigned UUID; never reuse")
    parser.add_argument("--expected-runtime-revision", required=True)
    parser.add_argument("--journal-dir", type=Path, required=True, help="existing owner-only POSIX directory")
    args = parser.parse_args()
    try:
        token = getpass.getpass("Owner bearer credential: ")
        receipt = guarded_mission(
            transport(args.origin.rstrip("/"), token),
            args.compiler_checkout,
            args.mission_id,
            args.expected_runtime_revision,
            args.journal_dir,
            mission,
        )
    except Exception:
        receipt = {"state": "INCOMPLETE", "reason": "transport_unavailable"}
    print(json.dumps(receipt, sort_keys=True))
    return 0 if receipt["state"] == "BOUNDED_MISSION_OBSERVED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
