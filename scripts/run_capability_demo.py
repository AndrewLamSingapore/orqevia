"""Exercise the live model registry, debate judge and shared notebook APIs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path

from app.notebook_certification_transport import local_open


BASE = "http://127.0.0.1:8000"
TOKEN = os.environ["ORQEVIA_SPINE_TOKEN"].strip()
ADMIN = os.environ["ORQEVIA_NOTEBOOK_ADMIN_TOKEN"].strip()
AGENT_TOKENS = json.loads(os.environ["ORQEVIA_NOTEBOOK_CERT_AGENT_TOKENS_JSON"])
REVISION = os.environ.get("ORQEVIA_RUNTIME_REVISION", "local").strip().lower()
SOURCE_TAG = re.sub(r"[^a-z0-9]", "", REVISION)[:12] or "local"
MODEL_ID = f"pilot.deep.{SOURCE_TAG}"
PROJECT_ID = f"CAPABILITY-PROJECT-{SOURCE_TAG.upper()}"
OUTPUT = Path(f"/data/capability-demo-{SOURCE_TAG}.json")


def request(method: str, path: str, body: dict | None = None, *, role: str = "OWNER", actor: str = "owner"):
    headers = {
        "Authorization": "Bearer " + (AGENT_TOKENS[actor] if role == "AGENT" else TOKEN),
        "Accept": "application/json",
        "Origin": BASE,
    }
    if role == "OWNER":
        headers.update(
            {
                "X-ORQEVIA-Actor": actor,
                "X-ORQEVIA-Role": "OWNER",
                "X-ORQEVIA-Notebook-Admin": ADMIN,
            }
        )
    else:
        headers.update({"X-ORQEVIA-Actor": actor, "X-ORQEVIA-Role": "AGENT"})
    data = None if body is None else json.dumps(body).encode("utf-8")
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        BASE + path,
        data=data,
        headers=headers,
        method=method,
    )
    with local_open(req, timeout=30) as response:
        raw = response.read()
        return response.status, json.loads(raw)


def main() -> int:
    artifact = hashlib.sha256(b"capability-demo-model").hexdigest()
    results = {}
    _, registered = request(
        "POST",
        "/api/model-registry/models",
        {
            "model_id": MODEL_ID,
            "version": "1.0.0",
            "provider": "ollama",
            "model_name": "gemma3:4b",
            "location": "local",
            "context_tokens": 8192,
            "output_tokens": 2048,
            "capabilities": ["text_generation"],
            "artifact_sha256": artifact,
            "source_url": "https://example.invalid/pilot.deep",
            "metadata": {"purpose": "capability demo", "runtime_revision": REVISION},
        },
    )
    results["registered"] = registered
    _, evaluated = request(
        "POST",
        f"/api/model-registry/models/{MODEL_ID}/1.0.0/evaluate",
        {
            "status": "PASS",
            "evidence_ref": "demo://model-evaluation",
            "checks": [{"name": "contract", "status": "PASS"}],
        },
    )
    results["evaluated"] = evaluated
    _, approved = request(
        "POST",
        f"/api/model-registry/models/{MODEL_ID}/1.0.0/approve",
        {
            "reason": "demo review complete",
            "compatibility": {
                "compatible": True,
                "evidence_ref": "demo://compatibility",
                "context_tokens": 8192,
                "output_tokens": 2048,
            },
        },
    )
    results["approved"] = approved
    _, activated = request(
        "POST",
        f"/api/model-registry/models/{MODEL_ID}/1.0.0/activate",
        {"reason": "demo activation"},
    )
    results["activated"] = activated
    _, assigned = request(
        "POST",
        "/api/model-registry/assignments/a02",
        {"model_id": MODEL_ID, "version": "1.0.0"},
    )
    results["assigned"] = assigned

    _, resolved = request(
        "POST",
        "/api/debates",
        {
            "question": "Which option should the project choose?",
            "judge_agent": "a26",
            "positions": [
                {
                    "agent_id": "a01",
                    "proposition": "Choose option A",
                    "evidence_refs": ["demo://evidence-a"],
                    "confidence": 0.8,
                },
                {
                    "agent_id": "a02",
                    "proposition": "Choose option A",
                    "evidence_refs": ["demo://evidence-b"],
                    "confidence": 0.7,
                },
                {
                    "agent_id": "a04",
                    "proposition": "Choose option B",
                    "evidence_refs": ["demo://evidence-c"],
                    "confidence": 0.6,
                },
            ],
        },
    )
    results["debate_resolved"] = resolved
    _, escalated = request(
        "POST",
        "/api/debates",
        {
            "question": "Is the disputed release safe?",
            "judge_agent": "a26",
            "positions": [
                {
                    "agent_id": "a01",
                    "proposition": "Yes",
                    "evidence_refs": ["demo://yes"],
                },
                {
                    "agent_id": "a02",
                    "proposition": "No",
                    "evidence_refs": ["demo://no"],
                },
            ],
        },
    )
    results["debate_escalated"] = escalated

    project_id = PROJECT_ID
    _, project = request(
        "POST",
        "/api/agent-notebooks/projects",
        {"project_id": project_id, "name": "Capability demonstration project"},
    )
    results["project"] = project
    for agent, permission in (("a02", "write"), ("a04", "read")):
        _, member = request(
            "POST",
            f"/api/agent-notebooks/projects/{project_id}/members",
            {"agent_id": agent, "permission": permission},
        )
        results[f"member_{agent}"] = member
    _, project_record = request(
        "POST",
        "/api/agent-notebooks/a02/records",
        {
            "section": "lessons_learned",
            "content": {"lesson": "Project membership grants bounded shared evidence access."},
            "source": "capability-demo",
            "scope": "project",
            "project_id": project_id,
            "verification_status": "verified_execution",
        },
    )
    results["project_record"] = project_record
    _, agent_read = request(
        "GET",
        f"/api/agent-notebooks/a02/records/{project_record['memory_id']}",
        role="AGENT",
        actor="a04",
    )
    results["agent_read"] = agent_read
    _, organization_record = request(
        "POST",
        "/api/agent-notebooks/a02/records",
        {
            "section": "lessons_learned",
            "content": {"lesson": "Approved organization knowledge is visible to eligible agents."},
            "source": "capability-demo-owner",
            "scope": "organization",
            "verification_status": "verified_execution",
        },
    )
    results["organization_record"] = organization_record
    OUTPUT.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "model": results["activated"].get("state"),
                "debate": results["debate_resolved"].get("decision"),
                "escalation": results["debate_escalated"].get("decision"),
                "project_record": results["project_record"].get("scope"),
                "organization_record": results["organization_record"].get("scope"),
                "runtime_revision": REVISION,
                "model_id": MODEL_ID,
                "output": str(OUTPUT),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
