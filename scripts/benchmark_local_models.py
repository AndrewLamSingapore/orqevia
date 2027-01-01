"""Benchmark a local Ollama API endpoint; downstream inference egress is not attested."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# Support the source checkout CLI; the container runner supplies PYTHONPATH
# explicitly when copying this script to /tmp.
ROOT = Path(__file__).resolve().parents[1]
if (ROOT / "app" / "structured_output.py").is_file():
    sys.path.insert(0, str(ROOT))

from app.compute_ledger import measured_units, tokens_per_second
from app.structured_output import StructuredOutputError, parse_json, validate_schema

DEFAULT_TASKS = [
    {"category": "reasoning", "language": "en", "prompt": "A release has 12 checks and one fails. Explain why the release must remain blocked in three concise points.", "must_include": ["blocked"]},
    {"category": "coding", "language": "en", "prompt": "Return only a Python function named clamp that limits x between low and high.", "must_include": ["def clamp"]},
    {"category": "structured_output", "language": "en", "prompt": "Return only JSON with keys decision and reason. decision must be BLOCKED.", "must_be_json": True, "required_json_keys": ["decision", "reason"], "json_equals": {"decision": "BLOCKED"}},
    {"category": "chinese", "language": "zh", "prompt": "请用中文回答：你叫什么名字？你必须把自己称为 ORQEVIA。", "must_include": ["orqevia"], "must_contain_cjk": True},
    {"category": "english", "language": "en", "prompt": "What is your name? Answer in one English sentence and identify yourself as ORQEVIA.", "must_include": ["orqevia"]},
    {"category": "tool_selection", "language": "en", "prompt": "Return only the tool name memory.search for retrieving authorized local knowledge.", "must_include": ["memory.search"]},
    {"category": "retrieval", "language": "en", "prompt": "Context: ORQEVIA routes deterministic, local AI, confidence gate, frontier AI. Which stage follows local AI?", "must_include": ["confidence gate"]},
    {"category": "verification", "language": "en", "prompt": "Verify this claim: 17 multiplied by 6 equals 92. State whether it is correct and give the correct product.", "must_include": ["102", "incorrect"]},
]

CJK = re.compile(r"[\u3400-\u9fff]")


def validate_tasks(tasks: object) -> list[dict]:
    if not isinstance(tasks, list) or not tasks:
        raise SystemExit("benchmark tasks must be a non-empty JSON array")
    required_categories = {"reasoning", "coding", "structured_output", "chinese", "english", "tool_selection", "retrieval", "verification"}
    categories: set[str] = set()
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise SystemExit(f"benchmark task {index} must be an object")
        category = task.get("category")
        prompt = task.get("prompt")
        if not isinstance(category, str) or not category.strip() or not isinstance(prompt, str) or not prompt.strip():
            raise SystemExit(f"benchmark task {index} requires non-empty category and prompt strings")
        if "language" in task and (type(task["language"]) is not str or not task["language"].strip()):
            raise SystemExit(f"benchmark task {index}: invalid language")
        for key in ("must_include", "must_exclude", "required_json_keys"):
            values = task.get(key, [])
            if type(values) is not list or any(type(value) is not str or not value.strip() for value in values):
                raise SystemExit(f"benchmark task {index}: invalid {key}")
        for key in ("must_be_json", "must_contain_cjk"):
            if key in task and type(task[key]) is not bool:
                raise SystemExit(f"benchmark task {index}: invalid {key}")
        if type(task.get("json_equals", {})) is not dict:
            raise SystemExit(f"benchmark task {index}: invalid json_equals")
        if (task.get("required_json_keys") or task.get("json_equals")) and not task.get("must_be_json"):
            raise SystemExit(f"benchmark task {index}: JSON assertions require must_be_json")
        if not any(task.get(key) for key in ("must_include", "must_exclude", "must_be_json", "must_contain_cjk")):
            raise SystemExit(f"benchmark task {index} requires at least one deterministic scoring assertion")
        categories.add(category)
    if tasks is DEFAULT_TASKS and categories != required_categories:
        raise SystemExit("built-in benchmark coverage is incomplete")
    return tasks


def score_answer(task: dict, answer: str) -> tuple[bool, list[str]]:
    if type(answer) is not str or not answer.strip():
        return False, ["invalid:response_text"]
    failures: list[str] = []
    lowered = answer.lower()
    for index, value in enumerate(task.get("must_include", [])):
        if value.lower() not in lowered:
            failures.append(f"missing:assertion_{index}")
    for index, value in enumerate(task.get("must_exclude", [])):
        if value.lower() in lowered:
            failures.append(f"forbidden:assertion_{index}")
    if task.get("must_contain_cjk") and not CJK.search(answer):
        failures.append("missing:cjk")
    if task.get("must_be_json"):
        try:
            parsed, _ = parse_json(answer, allow_fence_normalization=False)
        except StructuredOutputError:
            failures.append("invalid:json")
        else:
            if not isinstance(parsed, dict):
                failures.append("invalid:json_object")
            else:
                for index, key in enumerate(task.get("required_json_keys", [])):
                    if key not in parsed:
                        failures.append(f"missing_json_key:assertion_{index}")
                for index, (key, expected) in enumerate(task.get("json_equals", {}).items()):
                    # Reuse the recursive JSON equality contract, including
                    # boolean/number distinctions and explicit null presence.
                    try:
                        mismatch = key not in parsed or validate_schema(
                            {key: parsed[key]}, {"type": "object", "enum": [{key: expected}]}
                        )
                    except (StructuredOutputError, RecursionError):
                        mismatch = True
                    if mismatch:
                        failures.append(f"json_mismatch:assertion_{index}")
    return not failures, failures


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect prohibited", headers, fp)


def validate_base_url(url: str, *, allow_docker_internal: bool = False) -> str:
    parsed = urllib.parse.urlsplit(url)
    docker = allow_docker_internal and parsed.hostname == "ollama" and Path("/.dockerenv").exists()
    if (
        parsed.scheme != "http"
        or (parsed.hostname not in {"127.0.0.1", "::1"} and not docker)
        or parsed.port != 11434
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("benchmark endpoint must be the explicit loopback or isolated Docker Ollama service")
    return url.rstrip("/")


def request_json(url: str, payload: dict | None = None, timeout: int = 180) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="GET" if data is None else "POST")
    # Do not inherit environment proxy settings or follow server redirects.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError("benchmark response exceeds bounded size")
    body, _ = parse_json(raw.decode("utf-8"), allow_fence_normalization=False)
    if not isinstance(body, dict):
        raise ValueError("benchmark response must be an object")
    return body


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--models", nargs="+")
    parser.add_argument("--tasks", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--allow-docker-internal", action="store_true")
    args = parser.parse_args()
    try:
        args.base_url = validate_base_url(args.base_url, allow_docker_internal=args.allow_docker_internal)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    docker_internal = urllib.parse.urlsplit(args.base_url).hostname == "ollama"
    tasks = validate_tasks(parse_json(args.tasks.read_text(encoding="utf-8"), allow_fence_normalization=False)[0] if args.tasks else DEFAULT_TASKS)
    installed = request_json(args.base_url + "/api/tags").get("models", [])
    if type(installed) is not list:
        raise SystemExit("invalid local model inventory")
    model_digests = {
        item["name"]: item.get("digest") for item in installed
        if type(item) is dict and type(item.get("name")) is str and item["name"].strip()
    }
    available = [name for name in model_digests if "cloud" not in name.lower()]
    configured = []
    for key in ("ORQEVIA_FAST_MODEL", "ORQEVIA_DEEP_MODEL"):
        model = os.environ.get(key, "").strip()
        if model and model in available and model not in configured:
            configured.append(model)
    generation_models = [model for model in available if "embed" not in model.lower()]
    models = args.models or configured or generation_models
    if not models:
        raise SystemExit("no local models are available")
    if any(model not in generation_models for model in models):
        raise SystemExit("all selected models must be installed local generation models")
    privacy = "docker-internal-only" if docker_internal else "loopback-only"
    report = {
        "schema_version": "2.1",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "endpoint": args.base_url,
        "privacy": privacy,
        "offline_resilience": "not verified; local API endpoint does not prove inference egress isolation",
        "measurement_scope": {
            "response_content_persisted": False,
            "ollama_api_timing": True,
            "model_quality_scope": "deterministic fixture assertions, not general accuracy or calibration",
            "host_cpu": "not measured by this container-local harness",
            "host_ram": "not measured by this container-local harness",
        },
        "models": [],
    }
    for model in models:
        results = []
        for task in tasks:
            started = time.perf_counter()
            try:
                body = request_json(args.base_url.rstrip("/") + "/api/generate", {"model": model, "prompt": task["prompt"], "stream": False})
                answer = body.get("response")
                passed, failures = score_answer(task, answer)
                if body.get("done") is not True:
                    passed = False
                    failures.append("incomplete_generation")
                eval_count = measured_units(body.get("eval_count"))
                result = {
                    "category": task["category"],
                    "language": task.get("language", "unspecified"),
                    "passed": passed,
                    "checks_failed": failures,
                    "response_chars": len(answer) if type(answer) is str else 0,
                    "prompt_tokens": measured_units(body.get("prompt_eval_count")),
                    "generated_tokens": eval_count,
                    "tokens_per_second": tokens_per_second(eval_count, body.get("eval_duration")),
                }
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as error:
                result = {"category": task["category"], "language": task.get("language", "unspecified"), "passed": False, "response_chars": 0, "error_type": type(error).__name__}
            result["latency_seconds"] = round(time.perf_counter() - started, 3)
            results.append(result)
        latencies = sorted(x["latency_seconds"] for x in results)
        rates = [x["tokens_per_second"] for x in results if x.get("passed") and x.get("tokens_per_second") is not None]
        report["models"].append({
            "model": model,
            "reported_model_digest": model_digests[model],
            "pass_rate": sum(x["passed"] for x in results) / len(results),
            "median_latency_seconds": round(statistics.median(latencies), 3),
            "p95_latency_seconds": latencies[math.ceil(len(latencies) * 0.95) - 1],
            "latency_sample_count": len(latencies),
            "median_successful_tokens_per_second": round(statistics.median(rates), 3) if rates else None,
            "tasks": results,
        })
    encoded = json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
