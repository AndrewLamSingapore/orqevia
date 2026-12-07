"""Owner-run, synthetic Studio requirements canary; no customer endpoint or execution grant.

Run from the ORQEVIA checkout against an authorized HTTPS backend. This submits
one local-only structured request and validates the result; it does not deploy,
repair code, certify agents, or claim a complete construction mission.
"""

import argparse
import getpass
import hashlib
import json
import ssl
import time
import uuid
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

from studio.orqevia_backend.workspace.validation import validate


OBJECTIVE = (
    "Design a small stockroom inventory application called Workshop Stock. "
    "Track item names, current quantities and minimum quantities. "
    "Return only the declarative Studio inventory specification."
)
CAPABILITY = "responsibility.a02"
AGENT = "a02"
MAX_RESPONSE = 512 * 1024


def closed(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def text_field(limit):
    return {"type": "string", "minLength": 1, "maxLength": limit}


SPEC_SCHEMA = closed(
    {
        "version": {"type": "integer"},
        "template": text_field(20),
        "title": text_field(80),
        "record": text_field(40),
        "fields": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": closed({"id": text_field(20), "type": text_field(20), "label": text_field(40)}),
        },
    }
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique_object)


def valid_id(value):
    return isinstance(value, str) and str(uuid.UUID(value)) == value


def validate_spec(value):
    # Studio's normal validator strips extras; reject them before it is called.
    if type(value) is not dict or set(value) != set(SPEC_SCHEMA["required"]):
        raise ValueError("unexpected spec fields")
    fields = value["fields"]
    if (
        type(value["version"]) is not int
        or value["template"] != "inventory"
        or type(fields) is not list
        or any(type(field) is not dict or set(field) != {"id", "type", "label"} for field in fields)
    ):
        raise ValueError("unexpected inventory structure")
    clean = validate({"spec": value, "records": []})["spec"]
    if clean["title"] != "Workshop Stock":
        raise ValueError("objective title not satisfied")
    return clean


def request_body():
    return {
        "capability": CAPABILITY,
        "objective": OBJECTIVE,
        "context": (
            "Studio application spec v1: template inventory; ordered fields "
            "name/text, quantity/integer, minimum/integer; each field has id, type, label; "
            "record is a singular label. No records, code, commands or tools."
        ),
        "classification": "R0",
        "data_classification": "LOCAL_ONLY",
        "minimum_tier": "NANO",
        "priority": "low",
        "task_class": "planning",
        "max_cost_usd": 0,
        "response_format": "strict_json",
        "response_schema": SPEC_SCHEMA,
    }


def observe_stage(call, body, agent, validator, timeout=90, clock=time.monotonic, sleep=time.sleep):
    if not 0 < timeout <= 120:
        raise ValueError("timeout outside canary bound")
    capability = body["capability"]
    started = clock()
    reply = call("POST", "/api/agents/dispatch", body)
    if (
        reply.get("capability") != capability
        or reply.get("agent_path") != [agent]
        or not valid_id(reply.get("correlation_id"))
    ):
        raise ValueError("dispatch identity mismatch")
    queued = reply.get("job", {})
    job_id = queued.get("id")
    if not valid_id(job_id) or queued.get("agent") != agent:
        raise ValueError("job identity mismatch")
    receipt = {
        "classification": "OWNER_SYNTHETIC_REQUIREMENTS_CANARY_NOT_CERTIFICATION",
        "task_id": reply["correlation_id"],
        "job_id": job_id,
        "agent_id": agent,
        "capability_id": capability,
        "request_sha256": sha(canonical(body)),
    }
    while clock() - started < timeout:
        row = call("GET", "/api/compute-queue/jobs/" + job_id, None)
        if (
            row.get("id") != job_id
            or row.get("agent") != agent
            or row.get("data_classification") != "LOCAL_ONLY"
            or row.get("allow_cloud") != 0
            or row.get("external_execution") != 0
            or row.get("max_cost_usd") != 0
            or row.get("response_format") != "strict_json"
        ):
            raise ValueError("job policy mismatch")
        if row.get("status") == "completed":
            result = row.get("result")
            if (
                not isinstance(result, str)
                or len(result.encode("utf-8")) > 65536
                or not row.get("started_at")
                or not row.get("completed_at")
                or not isinstance(row.get("provider"), str)
                or not row["provider"].startswith("ollama-")
                or type(row.get("attempts")) is not int
                or row["attempts"] != 1
                or row.get("error")
            ):
                raise ValueError("worker evidence missing")
            spec = validator(parse(result))
            return {
                **receipt,
                "state": "SPEC_VALIDATED",
                "result_sha256": sha(result.encode("utf-8")),
                "spec_sha256": sha(canonical(spec)),
                "provider": row["provider"],
            }, spec
        if row.get("status") not in {"queued", "running"}:
            return {**receipt, "state": "INCOMPLETE", "reason": "terminal_or_unexpected_state"}, None
        sleep(min(1, max(0, timeout - (clock() - started))))
    return {**receipt, "state": "INCOMPLETE", "reason": "observation_timeout_no_resubmit"}, None


def observe(call, timeout=90, clock=time.monotonic, sleep=time.sleep):
    receipt, _ = observe_stage(call, request_body(), AGENT, validate_spec, timeout, clock, sleep)
    return receipt


def transport(origin, token):
    url = urlsplit(origin)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or url.path
        or url.query
        or url.fragment
    ):
        raise ValueError("provide an authorized HTTPS origin without path or credentials")
    if not token or any(char.isspace() for char in token):
        raise ValueError("invalid credential")
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))

    def call(method, path, body):
        request = Request(
            origin + path,
            data=canonical(body) if body is not None else None,
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
            method=method,
        )
        with opener.open(request, timeout=10) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("response exceeds limit")
        return parse(raw)

    return call


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="authorized HTTPS ORQEVIA backend origin")
    args = parser.parse_args()
    try:
        token = getpass.getpass("Owner bearer credential: ")
        result = observe(transport(args.origin.rstrip("/"), token))
    except Exception:
        # Never echo raw response bodies, URLs, prompts, credentials or errors.
        print(json.dumps({"state": "INCOMPLETE", "reason": "canary_rejected_or_dependency_unavailable"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0 if result["state"] == "SPEC_VALIDATED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
