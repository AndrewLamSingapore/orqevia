"""Isolated SDK wire -> canonical guarded interface -> real deterministic artifact.

The socketpair is a test-only interprocess channel, not a deployed MCP service.
The SDK process has no owner credential, backend endpoint or filesystem authority
granted by its tool. All policy and task authority remain in the backend fixture.
"""

import asyncio
import hashlib
import json
import os
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any

MAX_FRAME = 65536
ROOT = Path(__file__).resolve().parents[3]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def validate(content, idempotency_key):
    return (
        isinstance(content, str)
        and 0 < len(content.encode("utf-8")) <= 4096
        and isinstance(idempotency_key, str)
        and re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", idempotency_key) is not None
    )


def serve(fd, maxwell=False, variable=False):
    from mcp.server import MCPServer

    require(version("mcp") == "2.3.0", "Unreviewed SDK version")
    require(not os.getenv("ORQEVIA_SPINE_TOKEN"), "Unexpected inherited owner credential")
    with socket.socket(fileno=fd) as channel:
        channel.settimeout(10)
        with channel.makefile("rwb") as wire:
            server = MCPServer("orqevia-restricted-mission-fixture")

            def submit(content: str, idempotency_key: str) -> dict[str, Any]:
                if not validate(content, idempotency_key):
                    return {"status": 422}
                wire.write(
                    json.dumps({"content": content, "idempotency_key": idempotency_key}, ensure_ascii=True).encode()
                    + b"\n"
                )
                wire.flush()
                raw = wire.readline(MAX_FRAME + 1)
                require(raw and len(raw) <= MAX_FRAME, "Invalid mission bridge response")
                return json.loads(raw)

            if variable:
                @server.tool()
                def submit_maxwell_plan(content: str, idempotency_key: str) -> dict[str, Any]:
                    """Bounded educational workload JSON; no quotes, customer records or dispatch."""
                    return submit(content, idempotency_key)
            elif maxwell:
                @server.tool()
                def submit_maxwell_workload(content: str, idempotency_key: str) -> dict[str, Any]:
                    """Request one of two fixed educational workload cases. No quotes or crew dispatch."""
                    return submit(content, idempotency_key)
            else:
                @server.tool()
                def submit_sha256_mission(content: str, idempotency_key: str) -> dict[str, Any]:
                    """Submit bounded synthetic text for a local SHA-256 mission. No automatic retry."""
                    return submit(content, idempotency_key)
            server.run(transport="stdio")


def sign_recovery_artifact(raw, task_id, artifact_id, original_request, signer, grant_id):
    """Sign exact delivered synthetic bytes in the parent test oracle only."""
    from app.evidence_product import canonical_bytes
    from app.trust_fabric_v1 import DOMAIN, canonical
    from scripts.qualify_maxwell_cognitive_adapter import REVISION

    action_id = "mission-" + hashlib.sha256(canonical_bytes([task_id, artifact_id])).hexdigest()
    request_digest = hashlib.sha256(canonical_bytes(original_request)).hexdigest()
    grant = {
        "product": "maxwell", "issuer": "recovery-fixture", "key_id": "fixture-key",
        "action": action_id, "scope": "synthetic-read-only", "request_sha256": request_digest,
        "expires": "2026-12-17T00:05:00Z", "revoked": False,
    }
    fields = [
        DOMAIN, "maxwell", action_id, "recovery-fixture", "fixture-key", grant_id,
        "synthetic-read-only", "SYNTHETIC_ONLY", REVISION, "2026-12-17T00:00:00Z",
        "2026-12-17T00:05:00Z", request_digest, hashlib.sha256(raw).hexdigest(),
    ]
    record = {"fields": fields, "signature": signer.sign(canonical(fields)).hex()}
    return canonical(record).hex(), grant


def verify_recovered_signature(mission, artifact, public_key, grants):
    """Verify original signed bytes against separate test-oracle policy."""
    from copy import deepcopy
    from app.evidence_product import canonical_bytes
    from app.trust_fabric_v1 import verify_wire
    from scripts.qualify_maxwell_cognitive_adapter import REVISION

    wire = bytes.fromhex(mission["signed_wire"])
    pins = {("recovery-fixture", "fixture-key"): {
        "key": public_key, "not_before": "2026-12-17T00:00:00Z",
        "not_after": "2026-12-17T01:00:00Z", "revoked": False,
    }}
    clock = "2026-12-17T00:01:00Z"
    fields = json.loads(wire)["fields"]
    brief = json.loads(artifact.json())
    require(fields[2] == "mission-" + hashlib.sha256(
        canonical_bytes([mission["task_id"], mission["artifact_id"]])).hexdigest(),
        "Signature not bound to recovered mission and artifact IDs")
    require(fields[8] == REVISION == brief["source_revision"]
            and fields[11] == hashlib.sha256(canonical_bytes(brief["request"])).hexdigest(),
            "Signed request or source binding changed")
    require(verify_wire(wire, artifact.content, pins, grants, clock) == "VALID",
            "Original signature did not verify over recovered bytes")
    require(verify_wire(wire, artifact.content + b" ", pins, grants, clock) == "INVALID",
            "Altered recovered bytes accepted")
    require(verify_wire(wire, artifact.content, {}, grants, clock) == "UNKNOWN",
            "Missing trust pin accepted")
    revoked = deepcopy(grants)
    revoked[fields[5]]["revoked"] = True
    require(verify_wire(wire, artifact.content, pins, revoked, clock) == "INVALID",
            "Revoked recovery signature grant accepted")
    require(verify_wire(wire, artifact.content, pins, grants, fields[10]) == "INVALID",
            "Expired recovery signature accepted")


async def run_wire_client(sdk_python, tool_name, mode, forward, operations):
    parent, child = socket.socketpair()
    try:
        process = await asyncio.create_subprocess_exec(
            sdk_python,
            "-I",
            str(Path(__file__).resolve()),
            mode,
            str(child.fileno()),
            pass_fds=(child.fileno(),),
            env={"PATH": "/usr/bin:/bin", "HOME": os.environ["HOME"], "LANG": "C.UTF-8"},
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=MAX_FRAME,
        )
    except BaseException:
        parent.close()
        raise
    finally:
        child.close()

    async def bridge():
        reader, writer = await asyncio.open_connection(sock=parent, limit=MAX_FRAME)
        try:
            while raw := await reader.readline():
                require(len(raw) <= MAX_FRAME, "Oversized mission frame")
                result = await asyncio.to_thread(forward, json.loads(raw))
                writer.write(json.dumps(result).encode() + b"\n")
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    task = asyncio.create_task(bridge())
    sequence = 0

    async def send(message):
        process.stdin.write(json.dumps(message).encode() + b"\n")
        await process.stdin.drain()

    async def call(method, params):
        nonlocal sequence
        sequence += 1
        await send({"jsonrpc": "2.0", "id": sequence, "method": method, "params": params})
        raw = await process.stdout.readline()
        require(raw and len(raw) <= MAX_FRAME, "Missing or oversized MCP response")
        response = json.loads(raw)
        require(
            response.get("id") == sequence
            and response.get("jsonrpc") == "2.0"
            and "result" in response
            and "error" not in response,
            "Unexpected MCP response",
        )
        return response["result"]

    values = []
    try:
        async with asyncio.timeout(30):
            initialized = await call(
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "canonical-mission-probe", "version": "1"},
                },
            )
            require(initialized["protocolVersion"] == "2025-11-25", "Wrong protocol")
            await send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            listing = await call("tools/list", {})
            require(
                [tool["name"] for tool in listing["tools"]] == [tool_name],
                "Unexpected mission authority",
            )
            for content, key, status in operations:
                result = await call(
                    "tools/call",
                    {
                        "name": tool_name,
                        "arguments": {"content": content, "idempotency_key": key},
                    },
                )
                require(not result.get("isError"), "Unexpected tool protocol failure")
                require(
                    isinstance(result.get("structuredContent"), dict),
                    "Missing structured mission output from SDK",
                )
                value = result["structuredContent"]
                require(value["status"] == status, "Unexpected mission status")
                values.append(value)
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), timeout=5)
            await asyncio.wait_for(task, timeout=5)
        except TimeoutError:
            if process.returncode is None:
                process.kill()
                await process.wait()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise
    require(process.returncode == 0, "MCP process failed")
    return values


def variable_input(content):
    from app.deterministic_ops import parse_strict_json
    value = parse_strict_json(content)
    keys = {"operation", "container_size", "cartons", "skus",
            "special_handling", "max_crew", "target_half_hours"}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError("Unexpected workload fields")
    if (value["operation"] not in ("stuff", "unstuff")
            or value["container_size"] not in ("20ft", "40ft")
            or type(value["special_handling"]) is not bool
            or any(type(value[k]) is not int for k in
                   ("cartons", "skus", "max_crew", "target_half_hours"))
            or not 1 <= value["cartons"] <= 100000
            or not 1 <= value["skus"] <= min(value["cartons"], 1000)
            or not 1 <= value["max_crew"] <= 16
            or not 1 <= value["target_half_hours"] <= 336):
        raise ValueError("Workload exceeds fixture bounds")
    return value


def select_crew(rows, target_half_hours):
    from decimal import Decimal
    eligible = [row for row in rows
                if Decimal(row["planned_hours_per_worker"]) * 2 <= target_half_hours]
    best = min(eligible, key=lambda row: (Decimal(row["billable_worker_hours"]), row["crew"]),
               default=None)
    return best["crew"] if best else None


def compute_variable_brief(maxwell_checkout, request):
    from scripts.qualify_maxwell_cognitive_adapter import qualify
    cases = tuple((request["cartons"], request["skus"], crew, request["special_handling"])
                  for crew in range(1, request["max_crew"] + 1))
    result = qualify(maxwell_checkout, cases, operation=request["operation"],
                     container_size=request["container_size"])
    return {"scope": "SYNTHETIC_ONLY", "request": request, "source_revision": result["revision"],
            "rows": result["rows"], "recommended_crew": select_crew(result["rows"], request["target_half_hours"]),
            "receipt": result["receipt"], "commercial_quote": False, "crew_dispatch": False}


def check_variable(download, request):
    from copy import deepcopy
    from decimal import Decimal
    from app.evidence_product import validate_receipt
    from scripts.qualify_maxwell_cognitive_adapter import REVISION, independent_workload

    require(download.status_code == 200, "Variable artifact unavailable")
    require(hashlib.sha256(download.content).hexdigest() == download.headers["X-Artifact-SHA256"],
            "Variable artifact digest mismatch")
    brief = json.loads(download.json())
    rows = [{"cartons": request["cartons"], "skus": request["skus"], "crew": crew,
             "special_handling": request["special_handling"],
             **{k: str(v) for k, v in independent_workload(
                 request["cartons"], request["skus"], crew, request["special_handling"]).items()}}
            for crew in range(1, request["max_crew"] + 1)]
    require(brief["rows"] == rows and brief["request"] == request, "Variable parity mismatch")
    eligible = [(Decimal(row["billable_worker_hours"]), row["crew"]) for row in rows
                if Decimal(row["planned_hours_per_worker"]) <= Decimal(request["target_half_hours"]) / 2]
    require(brief["recommended_crew"] == (min(eligible)[1] if eligible else None),
            "Crew choice differs from independent oracle")
    require(brief["source_revision"] == REVISION and brief["scope"] == "SYNTHETIC_ONLY"
            and brief["commercial_quote"] is False and brief["crew_dispatch"] is False,
            "Variable scope mismatch")
    receipt = brief["receipt"]
    require(validate_receipt(receipt)["verdict"] == "VALID"
            and receipt["envelope"]["verification"]["state"] == "PARTIAL", "Receipt invalid or overstated")
    observation = {"revision": REVISION, "rows": rows, "operation": request["operation"],
                   "container_size": request["container_size"]}
    require(any(o.get("value") == observation for o in receipt["envelope"]["observations"]),
            "Receipt not bound to workload")
    altered = deepcopy(receipt)
    altered["envelope"]["observations"][0]["value"]["rows"][0]["crew"] += 1
    require(validate_receipt(altered)["verdict"] == "INVALID", "Tampering accepted")
    return brief


def verify_fresh_backend():
    """Reopen disposable canonical storage in a new Python interpreter.

    Verify original recovery, then bounded new admission and another restart.
    Serial disposable fixture only; no production or distributed admission.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import interface_contract as contract, open_access

    require(not open_access.enabled(), "Guarded mode required")
    request = json.load(sys.stdin)
    require(os.getpid() != request["parent_pid"], "Not a fresh process")
    headers, foreign = request["headers"], request["foreign"]
    app = FastAPI()
    app.include_router(contract.router)
    with TestClient(app, base_url="https://testserver") as client:
        for mission in request["missions"]:
            task_id, artifact_id = mission["task_id"], mission["artifact_id"]
            task = client.get(f"/interface/v1/tasks/{task_id}", headers=headers)
            require(task.status_code == 200 and task.json()["state"] == "COMPLETED",
                    "Persisted completed task not recovered")
            steps = task.json()["steps"]
            require(len(steps) == 1 and steps[0]["dispatch"]["model_calls"] == 0
                    and steps[0]["dispatch"]["artifact"]["artifact_id"] == artifact_id,
                    "Recovered task or artifact identity changed")
            artifact = client.get(f"/interface/v1/artifacts/{artifact_id}", headers=headers)
            require(artifact.status_code == 200
                    and hashlib.sha256(artifact.content).hexdigest() == mission["digest"]
                    and artifact.headers["X-Artifact-SHA256"] == mission["digest"],
                    "Persisted artifact changed")
            verify_recovered_signature(mission, artifact, request["public_key"], request["signature_grants"])
            replay = client.post("/interface/v1/objectives", headers=headers, json=mission["body"])
            require(replay.status_code == 202 and replay.json()["task_id"] == task_id
                    and replay.json()["idempotent_replay"], "Canonical replay created or lost task")
            changed = dict(mission["body"], context="modified recovery request")
            require(client.post("/interface/v1/objectives", headers=headers, json=changed).status_code == 409,
                    "Modified canonical replay accepted")
            require(client.get(f"/interface/v1/tasks/{task_id}", headers=foreign).status_code == 404
                    and client.get(f"/interface/v1/artifacts/{artifact_id}", headers=foreign).status_code == 404,
                    "Foreign recovery disclosed data")
        # Replay through a fresh SDK process without the old bridge cache.
        # Read only the existing canonical reservation and owned artifact;
        # the normal guarded endpoint still checks the original body digest.
        from fastapi import HTTPException
        from app.interface_client_checks import scope_is_current

        scope = "mcp.mission.maxwell-variable-fixture"
        admission_enabled = False
        admission_computations = 0
        previous_admission = request.get("admission_record")

        def recovered_forward(message):
            nonlocal admission_computations
            if not isinstance(message, dict) or set(message) != {"content", "idempotency_key"}:
                return {"status": 422}
            if not validate(message["content"], message["idempotency_key"]):
                return {"status": 422}
            if open_access.enabled():
                return {"status": 403}
            try:
                principal = contract.node.client_identity("mission", headers["Authorization"], scope)
                policy = contract.node.client_policy(principal)
                if (
                    not scope_is_current(policy, scope)
                    or not scope_is_current(policy, "objective.submit")
                    or policy.get("data_classification") != "LOCAL_ONLY"
                ):
                    return {"status": 403}
            except HTTPException as exc:
                return {"status": exc.status_code}
            try:
                submitted = variable_input(message["content"])
                submitted_json = json.dumps(submitted, sort_keys=True, allow_nan=False)
            except (ValueError, TypeError):
                return {"status": 422}
            database = Path(os.environ["ORQEVIA_DATA_DIR"]) / "interface.db"
            db = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
            try:
                prior = db.execute(
                    "SELECT task FROM requests WHERE client=? AND key=?",
                    (principal, message["idempotency_key"]),
                ).fetchone()
                count = db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]
            finally:
                db.close()
            if prior is None:
                if not admission_enabled:
                    return {"status": 409}
                # Serial disposable fixture only. Never redispatch an ambiguous reservation.
                if count >= 3:
                    return {"status": 429}
                if previous_admission is not None or message["idempotency_key"] != "fixture-three":
                    return {"status": 409}
                require(count == 2 and admission_computations == 0, "Unexpected admission baseline")
                brief = compute_variable_brief(Path(request["maxwell_checkout"]), submitted)
                admission_computations += 1
                response = client.post(
                    "/interface/v1/objectives", headers=headers,
                    json={"objective": "json_format",
                          "context": json.dumps(brief, sort_keys=True, allow_nan=False),
                          "deterministic_operation": "json_format",
                          "idempotency_key": message["idempotency_key"]},
                )
                if response.status_code != 202:
                    return {"status": response.status_code}
                value = response.json()
                require(not value["idempotent_replay"], "New admission unexpectedly replayed")
                return {"status": 202, "task_id": value["task_id"], "state": value["state"],
                        "idempotent_replay": False}
            if not prior[0]:
                return {"status": 409}
            task = client.get(f"/interface/v1/tasks/{prior[0]}", headers=headers)
            if task.status_code != 200 or task.json()["state"] != "COMPLETED":
                return {"status": 409}
            steps = task.json()["steps"]
            if len(steps) != 1 or steps[0]["dispatch"]["model_calls"] != 0:
                return {"status": 409}
            artifact_id = steps[0]["dispatch"]["artifact"]["artifact_id"]
            artifact = client.get(f"/interface/v1/artifacts/{artifact_id}", headers=headers)
            if artifact.status_code != 200 or hashlib.sha256(artifact.content).hexdigest() != artifact.headers.get(
                "X-Artifact-SHA256"
            ):
                return {"status": 409}
            brief = json.loads(artifact.json())
            if submitted_json != json.dumps(brief["request"], sort_keys=True, allow_nan=False):
                return {"status": 409}
            response = client.post(
                "/interface/v1/objectives",
                headers=headers,
                json={
                    "objective": "json_format",
                    "context": json.dumps(brief, sort_keys=True, allow_nan=False),
                    "deterministic_operation": "json_format",
                    "idempotency_key": message["idempotency_key"],
                },
            )
            if response.status_code != 202:
                return {"status": response.status_code}
            value = response.json()
            require(value["idempotent_replay"] and value["task_id"] == prior[0], "Unexpected fresh wire dispatch")
            return {
                "status": 202,
                "task_id": value["task_id"],
                "state": value["state"],
                "idempotent_replay": value["idempotent_replay"],
            }

        first, second = request["missions"]
        first_key, second_key = first["body"]["idempotency_key"], second["body"]["idempotency_key"]
        first_input = json.dumps(json.loads(first["body"]["context"])["request"], sort_keys=True)
        second_input = json.dumps(json.loads(second["body"]["context"])["request"], sort_keys=True)
        recovered = asyncio.run(run_wire_client(
            request["sdk_python"], "submit_maxwell_plan", "--serve-variable", recovered_forward,
            [(first_input, first_key, 202), (second_input, second_key, 202),
             (second_input, first_key, 409), ("not JSON", first_key, 422),
             (first_input, "unknown-recovery-key", 409)],
        ))
        for actual, expected in zip(recovered[:2], (first, second)):
            require(actual["task_id"] == expected["task_id"] and actual["idempotent_replay"],
                    "Fresh MCP wire did not recover original task")
        require(all(set(value) == {"status"} for value in recovered[2:]), "Denied recovery disclosed data")
        admission_enabled = True
        new_request = {"operation": "stuff", "container_size": "40ft", "cartons": 360,
                       "skus": 12, "special_handling": False, "max_crew": 6, "target_half_hours": 6}
        new_input = json.dumps(new_request)
        new_key = "fixture-three"
        malformed_before, admitted, replayed, conflict, denied, malformed = asyncio.run(run_wire_client(
            request["sdk_python"], "submit_maxwell_plan", "--serve-variable", recovered_forward,
            [(json.dumps(dict(new_request, cartons=True)), new_key, 422),
             (new_input, new_key, 202), (json.dumps(new_request, sort_keys=True), new_key, 202),
             (second_input, new_key, 409), (new_input, "fixture-four", 429),
             (json.dumps(dict(new_request, cartons=True)), "invalid-new", 422)],
        ))
        require(admitted["idempotent_replay"] == bool(previous_admission)
                and replayed["idempotent_replay"] and admitted["task_id"] == replayed["task_id"],
                "New admission or restart replay mismatch")
        require(admission_computations == (0 if previous_admission else 1),
                "Unexpected new workload computation count")
        require(all(set(value) == {"status"} for value in (malformed_before, conflict, denied, malformed)),
                "Admission denial disclosed data")
        new_task = admitted["task_id"]
        require(new_task not in {first["task_id"], second["task_id"]}, "New mission not distinct")
        task = client.get(f"/interface/v1/tasks/{new_task}", headers=headers)
        require(task.status_code == 200 and task.json()["state"] == "COMPLETED",
                "New mission did not complete")
        steps = task.json()["steps"]
        require(len(steps) == 1 and steps[0]["dispatch"]["model_calls"] == 0, "Unexpected new model execution")
        new_artifact = steps[0]["dispatch"]["artifact"]["artifact_id"]
        artifact = client.get(f"/interface/v1/artifacts/{new_artifact}", headers=headers)
        check_variable(artifact, new_request)
        admission_record = {"task_id": new_task, "artifact_id": new_artifact,
                            "digest": hashlib.sha256(artifact.content).hexdigest()}
        require(not previous_admission or admission_record == previous_admission,
                "New mission changed across second restart")
        require(client.get(f"/interface/v1/tasks/{new_task}", headers=foreign).status_code == 404
                and client.get(f"/interface/v1/artifacts/{new_artifact}", headers=foreign).status_code == 404,
                "Foreign new mission disclosed")
        for original in request["missions"]:
            retained = client.get(f"/interface/v1/artifacts/{original['artifact_id']}", headers=headers)
            require(retained.status_code == 200
                    and hashlib.sha256(retained.content).hexdigest() == original["digest"],
                    "Original artifact changed after admission")
        policies = json.loads(os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"])
        policies.pop("mission")
        os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"] = json.dumps(policies)
        require(client.post("/interface/v1/objectives", headers=headers,
                            json=request["missions"][0]["body"]).status_code == 401,
                "Revoked canonical replay accepted")
        (revoked_wire,) = asyncio.run(run_wire_client(
            request["sdk_python"], "submit_maxwell_plan", "--serve-variable", recovered_forward,
            [(first_input, first_key, 401)],
        ))
        require(set(revoked_wire) == {"status"}, "Revoked wire recovery disclosed data")
        (revoked_new,) = asyncio.run(run_wire_client(
            request["sdk_python"], "submit_maxwell_plan", "--serve-variable", recovered_forward,
            [(new_input, "revoked-new", 401)],
        ))
        require(set(revoked_new) == {"status"}, "Revoked admission disclosed data")
    for filename, table in (("interface.db", "requests"), ("objectives.db", "objectives")):
        with sqlite3.connect(Path(os.environ["ORQEVIA_DATA_DIR"]) / filename) as db:
            require(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 3,
                    "Fresh backend created duplicate mission")
    print("CANONICAL_FRESH_PROCESS_RECOVERY_OK")
    print("SIGNED_ORIGINAL_ARTIFACT_RECOVERY_OK")
    print("FRESH_MCP_WIRE_REPLAY_OK")
    print("RESTART_ADMISSION_RECORD=" + json.dumps(admission_record, sort_keys=True))


async def qualify_tls_replay(app, sdk_python, headers, foreign, content, key, task_id, artifact_id, digest):
    """Actual TCP/TLS adapter replay; disposable trust anchor, no external MCP endpoint."""
    import ssl
    import ipaddress
    from datetime import datetime, timedelta, timezone
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    import httpx
    import uvicorn

    with tempfile.TemporaryDirectory(prefix="orqevia-mcp-tls-") as directory:
        signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ORQEVIA disposable loopback")])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(signing_key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(minutes=10))
                .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                               critical=False)
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .sign(signing_key, hashes.SHA256()))
        cert_path = Path(directory) / "fixture.pem"
        key_path = Path(directory) / "fixture-key.pem"
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(signing_key.private_bytes(serialization.Encoding.PEM,
                             serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        key_path.chmod(0o600)
        del signing_key
        trust = ssl.create_default_context(cafile=str(cert_path))
        trust.minimum_version = ssl.TLSVersion.TLSv1_2
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(8)
            listener.setblocking(False)
            port = listener.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(
                app, host="127.0.0.1", port=port, access_log=False, log_level="warning",
                lifespan="off", proxy_headers=False, timeout_graceful_shutdown=2,
                ssl_certfile=str(cert_path), ssl_keyfile=str(key_path),
            ))
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(5):
                    while not server.started:
                        require(not task.done(), "TLS listener failed to start")
                        await asyncio.sleep(0.02)
                async def handshake(context, hostname, expected):
                    try:
                        _, writer = await asyncio.wait_for(asyncio.open_connection(
                            "127.0.0.1", port, ssl=context, server_hostname=hostname), timeout=5)
                    except ssl.SSLCertVerificationError:
                        require(not expected, "Trusted fixture certificate rejected")
                        return
                    try:
                        require(expected, "Untrusted certificate or wrong hostname accepted")
                        peer = writer.get_extra_info("ssl_object")
                        require(peer.version() in ("TLSv1.2", "TLSv1.3"), "Weak TLS negotiation")
                        require(hashlib.sha256(peer.getpeercert(binary_form=True)).digest()
                                == cert.fingerprint(hashes.SHA256()), "Wrong TLS peer certificate")
                    finally:
                        writer.close()
                        await writer.wait_closed()

                await handshake(ssl.create_default_context(), "127.0.0.1", False)
                await handshake(trust, "wrong.invalid", False)
                await handshake(trust, "127.0.0.1", True)
                endpoint = f"https://127.0.0.1:{port}"
                route = "/fixture-mcp-sha256"
                payload = {"content": content, "idempotency_key": key}
                async with httpx.AsyncClient(base_url=endpoint, verify=trust,
                                             trust_env=False, timeout=5) as raw:
                    require((await raw.post(route, json=payload)).status_code == 401,
                            "TLS missing credential accepted")
                    require((await raw.post(route, headers=dict(headers, Authorization="Bearer wrong"),
                                            json=payload)).status_code == 401, "TLS wrong credential accepted")
                    require((await raw.get(f"/interface/v1/tasks/{task_id}", headers=foreign)).status_code == 404,
                            "TLS foreign task disclosed")
                    require((await raw.get(f"/interface/v1/artifacts/{artifact_id}", headers=foreign)).status_code == 404,
                            "TLS foreign artifact disclosed")
                    result = await raw.get(f"/interface/v1/artifacts/{artifact_id}", headers=headers)
                    require(result.status_code == 200 and hashlib.sha256(result.content).hexdigest()
                            == result.headers.get("X-Artifact-SHA256") == digest,
                            "TLS artifact integrity mismatch")
                    require(result.json() == hashlib.sha256(content.encode()).hexdigest(),
                            "TLS independent result mismatch")
                with httpx.Client(base_url=endpoint, verify=trust, trust_env=False, timeout=5) as transport:
                    def forward(message):
                        response = transport.post(route, headers=headers, json=message)
                        if response.status_code != 202:
                            return {"status": response.status_code}
                        value = response.json()
                        return {"status": 202, "task_id": value["task_id"], "state": value["state"],
                                "idempotent_replay": value["idempotent_replay"]}
                    replay, conflict = await run_wire_client(sdk_python, "submit_sha256_mission",
                        "--serve", forward, [(content, key, 202), ("changed TLS replay", key, 409)])
                    require(replay["task_id"] == task_id and replay["idempotent_replay"]
                            and set(conflict) == {"status"}, "TLS wire replay or conflict mismatch")
                    # Revoke only the disposable grant and restore it before existing tests.
                    original = os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"]
                    policies = json.loads(original)
                    policies.pop("mission")
                    os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"] = json.dumps(policies)
                    try:
                        (revoked,) = await run_wire_client(sdk_python, "submit_sha256_mission",
                            "--serve", forward, [(content, key, 401)])
                        require(set(revoked) == {"status"}, "TLS revoked replay disclosed data")
                    finally:
                        os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"] = original
            finally:
                server.should_exit = True
                await asyncio.wait_for(task, timeout=5)
            require(task.done() and not task.cancelled(), "TLS listener shutdown incomplete")


async def qualify_native_guarded_mission(sdk_python):
    """Real native SDK Streamable HTTP to the existing guarded adapter via private IPC."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import interface_contract as contract, open_access

    require(not open_access.enabled(), "Guarded mode required")
    principals = ("fixture-mission-one", "fixture-mission-two")
    credentials = {principal: secrets.token_urlsafe(32) for principal in principals}
    policies = {principal: {"token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                            "expires_at": time.time() + 180,
                            "capabilities": ["mcp.mission.sha256", "objective.submit",
                                             "task.read", "artifact.read"],
                            "data_classification": "LOCAL_ONLY"}
                for principal, token in credentials.items()}
    os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"] = json.dumps(policies)
    headers = {principal: {"X-Client-ID": principal, "Authorization": "Bearer " + token}
               for principal, token in credentials.items()}
    app = FastAPI()
    app.include_router(contract.router)
    app.add_api_route("/fixture-mcp-sha256", contract.submit_sha256_mission,
                      methods=["POST"], status_code=202)
    records = {}
    with TestClient(app, base_url="https://testserver") as client:
        def forward(message):
            if not isinstance(message, dict) or set(message) != {"principal", "content", "idempotency_key"}:
                return {"status": 422}
            principal = message["principal"]
            if not isinstance(principal, str) or principal not in headers:
                return {"status": 403}
            # This channel is inherited only by the reviewed SDK test process.
            # No tool argument or HTTP identity header can select this principal.
            response = client.post("/fixture-mcp-sha256", headers=headers[principal],
                                   json={"content": message["content"],
                                         "idempotency_key": message["idempotency_key"]})
            if response.status_code != 202:
                return {"status": response.status_code}
            value = response.json()
            if not value["idempotent_replay"]:
                require(principal not in records, "Duplicate new mission")
                records[principal] = value["task_id"]
            return {"status": 202, "task_id": value["task_id"], "state": value["state"],
                    "idempotent_replay": value["idempotent_replay"]}

        parent, child = socket.socketpair()
        try:
            process = await asyncio.create_subprocess_exec(
                sdk_python, "-I", str(Path(__file__).with_name("qualify_mcp_stdio.py").resolve()),
                "--native-guarded-mission-probe", str(child.fileno()),
                pass_fds=(child.fileno(),),
                env={"PATH": "/usr/bin:/bin", "HOME": os.environ["HOME"], "LANG": "C.UTF-8"},
                stdout=asyncio.subprocess.PIPE)
        except BaseException:
            parent.close()
            raise
        finally:
            child.close()

        async def bridge():
            reader, writer = await asyncio.open_connection(sock=parent, limit=MAX_FRAME)
            try:
                while raw := await reader.readline():
                    require(len(raw) <= MAX_FRAME, "Oversized native mission frame")
                    result = await asyncio.to_thread(forward, json.loads(raw))
                    writer.write(json.dumps(result).encode() + b"\n")
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        task = asyncio.create_task(bridge())
        try:
            output, _ = await asyncio.wait_for(process.communicate(), timeout=60)
            await asyncio.wait_for(task, timeout=5)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        require(process.returncode == 0, "Native guarded mission SDK probe failed")
        reports = [json.loads(line) for line in output.decode().splitlines() if line.startswith("{")]
        require(len(reports) == 1 and reports[0].get("native_guarded_mission_wire") is True
                and reports[0].get("native_mcp_loopback_tls") is True
                and reports[0].get("native_tls_untrusted_and_wrong_hostname_denied") is True,
                "Missing verified native TLS mission evidence")
        require(set(records) == set(principals) and len(set(records.values())) == 2,
                "Native mission identity isolation failed")
        for principal, task_id in records.items():
            stranger = next(item for item in principals if item != principal)
            result = client.get(f"/interface/v1/tasks/{task_id}", headers=headers[principal])
            require(result.status_code == 200 and result.json()["state"] == "COMPLETED",
                    "Native mission did not complete")
            steps = result.json()["steps"]
            require(len(steps) == 1 and steps[0]["dispatch"]["model_calls"] == 0,
                    "Unexpected native mission model execution")
            artifact_id = steps[0]["dispatch"]["artifact"]["artifact_id"]
            artifact = client.get(f"/interface/v1/artifacts/{artifact_id}", headers=headers[principal])
            require(artifact.status_code == 200
                    and hashlib.sha256(artifact.content).hexdigest() == artifact.headers["X-Artifact-SHA256"]
                    and artifact.json() == hashlib.sha256(("native-" + principal).encode()).hexdigest(),
                    "Native mission artifact mismatch")
            require(client.get(f"/interface/v1/tasks/{task_id}", headers=headers[stranger]).status_code == 404
                    and client.get(f"/interface/v1/artifacts/{artifact_id}",
                                   headers=headers[stranger]).status_code == 404,
                    "Native mission foreign ownership bypass")
        policies.pop(principals[0])
        os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"] = json.dumps(policies)
        require(forward({"principal": principals[0], "content": "native-" + principals[0],
                         "idempotency_key": "shared-key"}) == {"status": 401},
                "Revoked canonical mission grant accepted")
        for filename, table in (("interface.db", "requests"), ("objectives.db", "objectives")):
            with sqlite3.connect(Path(os.environ["ORQEVIA_DATA_DIR"]) / filename) as db:
                require(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 2,
                        "Native mission duplicate durable execution")
    print(json.dumps({"scope": "ISOLATED_NATIVE_GUARDED_MISSION", "mission_count": 2,
                      "model_calls": 0, "native_guarded_mission_wire": True,
                      "same_key_distinct_subjects": True, "replay_conflict_denial": True,
                      "foreign_artifact_denied": True, "canonical_revocation_denied": True,
                      "independent_result_verified": True, "sdk_authorization": reports[0],
                      "native_mcp_loopback_tls": True, "external_issuer": False,
                      "external_mcp_tls": False, "production": False}))


async def probe(sdk_python, maxwell_checkout=None, variable=False):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app import interface_contract as contract, open_access
    from app.interface_client_checks import scope_is_current

    require(not open_access.enabled(), "Guarded mode required")
    maxwell = maxwell_checkout is not None
    scope = ("mcp.mission.maxwell-variable-fixture" if variable else
             "mcp.mission.maxwell-fixture" if maxwell else "mcp.mission.sha256")
    tool_name = ("submit_maxwell_plan" if variable else
                 "submit_maxwell_workload" if maxwell else "submit_sha256_mission")
    qualification = None
    qualification_count = 0
    fixtures = {"maxwell-fixture-one": 0, "maxwell-fixture-two": 1}

    def maxwell_brief(case):
        nonlocal qualification, qualification_count
        from scripts.qualify_maxwell_cognitive_adapter import qualify
        if qualification is None:
            qualification = qualify(maxwell_checkout)
            qualification_count += 1
        return {"scope": "SYNTHETIC_ONLY", "case": case, "source_revision": qualification["revision"],
                "operation": "unstuff", "container_size": "40ft",
                "estimate": qualification["rows"][fixtures[case]],
                "receipt": qualification["receipt"],
                "commercial_quote": False, "crew_dispatch": False}
    variable_cache = {}

    def variable_brief(request):
        nonlocal qualification_count
        result = compute_variable_brief(maxwell_checkout, request)
        qualification_count += 1
        return result

    token = secrets.token_urlsafe(32)
    other = secrets.token_urlsafe(32)
    policies = {
        name: {
            "token_sha256": hashlib.sha256(value.encode()).hexdigest(),
            "expires_at": time.time() + 300,
            "capabilities": [scope, "objective.submit", "task.read", "artifact.read"],
            "data_classification": "LOCAL_ONLY",
        }
        for name, value in (("mission", token), ("other", other))
    }

    def publish():
        os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"] = json.dumps(policies)

    publish()
    headers = {"X-Client-ID": "mission", "Authorization": "Bearer " + token}
    foreign = {"X-Client-ID": "other", "Authorization": "Bearer " + other}
    app = FastAPI()
    app.include_router(contract.router)
    if not maxwell:
        # This route is mounted only in the disposable ASGI test app. The
        # production contract exports a function, not an external MCP route.
        app.add_api_route("/fixture-mcp-sha256", contract.submit_sha256_mission,
                          methods=["POST"], status_code=202)

    with TestClient(app, base_url="https://testserver") as client:
        if not maxwell:
            candidate = {"content": "authorization-negative", "idempotency_key": "denied"}
            route = "/fixture-mcp-sha256"
            require(client.post(route, json=candidate).status_code == 401, "Missing credential accepted")
            require(client.post(route, headers=dict(headers, Authorization="Bearer wrong"),
                                json=candidate).status_code == 401, "Wrong credential accepted")
            require(client.post("http://testserver" + route,
                                headers=dict(headers, **{"X-Forwarded-Proto": "https"}),
                                json=candidate).status_code == 426, "Forged TLS accepted")
            require(client.post(route, headers=dict(headers, **{"X-Orqevia-Client-ID": "other"}),
                                json=candidate).status_code == 400, "Conflicting principal accepted")
            baseline = dict(policies["mission"])
            for label, change, expected in (
                    ("expired", {"expires_at": time.time() - 1}, 403),
                    ("null expiry", {"expires_at": None}, 403),
                    ("missing mission scope", {"capabilities": ["objective.submit"]}, 403),
                    ("missing objective scope", {"capabilities": [scope]}, 403),
                    ("cloud permission", {"data_classification": "CLOUD_PERMITTED"}, 403),
                    ("sensitive classification", {"data_classification": "SENSITIVE"}, 403),
                    ("restricted classification", {"data_classification": "RESTRICTED"}, 403),
                    ("invalid classification", {"data_classification": "PUBLIC"}, 503),
                    ("owner role", {"role": "OWNER"}, 403)):
                policies["mission"] = dict(baseline, **change)
                publish()
                observed = client.post(route, headers=headers, json=candidate).status_code
                require(observed == expected,
                        f"Restricted mission policy {label}: expected {expected}, got {observed}")
            for missing in ("expires_at", "data_classification"):
                policies["mission"] = dict(baseline)
                policies["mission"].pop(missing)
                publish()
                require(client.post(route, headers=headers, json=candidate).status_code == 403,
                        f"Missing explicit mission policy field accepted: {missing}")
            # Retired amounts, including formerly malformed types, carry no
            # authority. They cannot restore a missing scope or cloud access.
            legacy_values = (False, True, 1, -1, "invalid", None, {"legacy": 1})
            for legacy in legacy_values:
                for change in ({"capabilities": [scope]}, {"data_classification": "CLOUD_PERMITTED"}):
                    policies["mission"] = dict(baseline, max_cost_usd=legacy, **change)
                    publish()
                    require("max_cost_usd" not in contract.node.client_policy("mission"),
                            "Retired monetary field leaked into authorization")
                    require(client.post(route, headers=headers, json=candidate).status_code == 403,
                            "Retired monetary field influenced restricted admission")
            policies["mission"] = baseline
            publish()
            for value in (dict(candidate, objective="arbitrary"), dict(candidate, client_id="other"),
                          dict(candidate, content="x" * 4097), dict(candidate, idempotency_key="bad key")):
                require(client.post(route, headers=headers, json=value).status_code == 422,
                        "Invalid mission arguments accepted")
            os.environ["ORQEVIA_OPEN_ACCESS"] = "1"
            try:
                require(client.post(route, headers=headers, json=candidate).status_code == 403,
                        "Open-access mission bypass")
            finally:
                os.environ["ORQEVIA_OPEN_ACCESS"] = "0"


        def forward(message):
            # The channel binds one server-selected principal. No identity,
            # endpoint, operation, cost, or general objective comes from the SDK.
            if not isinstance(message, dict) or set(message) != {"content", "idempotency_key"}:
                return {"status": 422}
            if not validate(message["content"], message["idempotency_key"]):
                return {"status": 422}
            if not maxwell:
                response = client.post("/fixture-mcp-sha256", headers=headers, json=message)
                if response.status_code != 202:
                    return {"status": response.status_code}
                value = response.json()
                return {"status": 202, "task_id": value["task_id"], "state": value["state"],
                        "idempotent_replay": value["idempotent_replay"]}
            if maxwell and not variable and message["content"] not in fixtures:
                return {"status": 422}
            if open_access.enabled():
                return {"status": 403}
            try:
                principal = contract.node.client_identity("mission", headers["Authorization"], scope)
                policy = contract.node.client_policy(principal)
                if (
                    not scope_is_current(policy, scope)
                    or not scope_is_current(policy, "objective.submit")
                    or policy.get("data_classification") != "LOCAL_ONLY"
                ):
                    return {"status": 403}
            except HTTPException as exc:
                return {"status": exc.status_code}
            if variable:
                try:
                    request = variable_input(message["content"])
                except ValueError:
                    return {"status": 422}
                key = message["idempotency_key"]
                canonical = json.dumps(request, sort_keys=True, allow_nan=False)
                if key in variable_cache:
                    previous, payload = variable_cache[key]
                    if canonical != previous:
                        return {"status": 409}
                else:
                    if len(variable_cache) >= 2:
                        return {"status": 429}
                    payload = json.dumps(variable_brief(request), sort_keys=True, allow_nan=False)
                    variable_cache[key] = (canonical, payload)
            else:
                payload = json.dumps(maxwell_brief(message["content"]), sort_keys=True, allow_nan=False) if maxwell else message["content"]
            operation = "json_format" if maxwell else "sha256"
            response = client.post(
                "/interface/v1/objectives",
                headers=headers,
                json={
                    "objective": operation,
                    "context": payload,
                    "deterministic_operation": operation,
                    "idempotency_key": message["idempotency_key"],
                },
            )
            if response.status_code != 202:
                return {"status": response.status_code}
            value = response.json()
            return {
                "status": 202,
                "task_id": value["task_id"],
                "state": value["state"],
                "idempotent_replay": value["idempotent_replay"],
            }

        async def run_client(operations):
            mode = "--serve-variable" if variable else "--serve-maxwell" if maxwell else "--serve"
            return await run_wire_client(sdk_python, tool_name, mode, forward, operations)

        content, key = ("maxwell-fixture-one" if maxwell else "orqevia-mcp-canonical-mission"), "fixture-one"
        modified = "maxwell-fixture-two" if maxwell else "modified"
        if variable:
            first_request = {"operation": "unstuff", "container_size": "40ft", "cartons": 735,
                             "skus": 14, "special_handling": True, "max_crew": 8, "target_half_hours": 8}
            second_request = {"operation": "stuff", "container_size": "20ft", "cartons": 200,
                              "skus": 5, "special_handling": False, "max_crew": 3, "target_half_hours": 1}
            content = json.dumps(first_request)
            modified = json.dumps(second_request)
        first, changed, invalid = await run_client(
            [
                (content, key, 202),
                (modified, key, 409),
                ("", "invalid", 422),
            ]
        )
        require(not first["idempotent_replay"], "Initial mission was a replay")
        task_id = first["task_id"]
        replay_content = json.dumps(first_request, sort_keys=True) if variable else content
        (repeated,) = await run_client([(replay_content, key, 202)])
        require(
            repeated["task_id"] == task_id and repeated["idempotent_replay"],
            "Restarted MCP client did not recover original task",
        )
        if not maxwell:
            try:
                for legacy in legacy_values:
                    policies["mission"] = dict(baseline, max_cost_usd=legacy)
                    publish()
                    response = client.post(route, headers=headers,
                                           json={"content": content, "idempotency_key": key})
                    require(response.status_code == 202, "Legacy amount blocked authorized local mission")
                    value = response.json()
                    require(value["task_id"] == task_id and value["idempotent_replay"],
                            "Legacy amount altered the original mission identity")
            finally:
                policies["mission"] = baseline
                publish()
        require(set(changed) == {"status"} and set(invalid) == {"status"}, "Error disclosed data")
        status = client.get(f"/interface/v1/tasks/{task_id}", headers=headers)
        require(
            status.status_code == 200 and status.json()["state"] == "COMPLETED", "Canonical mission did not complete"
        )
        steps = status.json()["steps"]
        require(len(steps) == 1 and steps[0]["dispatch"]["model_calls"] == 0, "Unexpected model execution")
        artifact_id = steps[0]["dispatch"]["artifact"]["artifact_id"]
        downloaded = client.get(f"/interface/v1/artifacts/{artifact_id}", headers=headers)
        require(downloaded.status_code == 200, "Artifact delivery failed")
        require(
            hashlib.sha256(downloaded.content).hexdigest() == downloaded.headers["X-Artifact-SHA256"],
            "Artifact integrity mismatch",
        )
        if variable:
            brief = check_variable(downloaded, first_request)
            require(brief["recommended_crew"] is not None, "Expected feasible synthetic scenario")
            invalid_requests = [
                json.dumps(dict(first_request, cartons=True)),
                json.dumps(dict(first_request, skus=736)),
                json.dumps(dict(first_request, max_crew=17)),
                json.dumps(dict(first_request, target_half_hours=0)),
                json.dumps(dict(first_request, customer="not permitted")),
                json.dumps(dict(first_request, special_handling="true")),
                content[:-1] + ', "cartons": 1}',
                "not JSON",
            ]
            negative = await run_client([(value, "invalid-variable", 422) for value in invalid_requests])
            require(all(set(value) == {"status"} for value in negative), "Invalid request disclosed data")
            require(qualification_count == 1, "Denied input computed")
            (second,) = await run_client([(modified, "fixture-two", 202)])
            require(second["task_id"] != task_id and not second["idempotent_replay"], "Second mission not distinct")
            second_status = client.get(f"/interface/v1/tasks/{second['task_id']}", headers=headers)
            require(second_status.status_code == 200 and second_status.json()["state"] == "COMPLETED",
                    "Second mission not complete")
            second_steps = second_status.json()["steps"]
            require(len(second_steps) == 1 and second_steps[0]["dispatch"]["model_calls"] == 0,
                    "Unexpected model execution")
            second_id = second_steps[0]["dispatch"]["artifact"]["artifact_id"]
            second_brief = check_variable(client.get(f"/interface/v1/artifacts/{second_id}", headers=headers),
                                          second_request)
            require(second_brief["recommended_crew"] is None, "Infeasible scenario did not abstain")
            (excess,) = await run_client([(content, "fixture-three", 429)])
            require(set(excess) == {"status"} and qualification_count == 2, "Fixture budget not enforced")
            require(client.get(f"/interface/v1/tasks/{second['task_id']}", headers=foreign).status_code == 404
                    and client.get(f"/interface/v1/artifacts/{second_id}", headers=foreign).status_code == 404,
                    "Foreign second mission disclosed")
        elif maxwell:
            from copy import deepcopy
            from app.evidence_product import validate_receipt
            from scripts.qualify_maxwell_cognitive_adapter import REVISION, independent_workload
            brief = json.loads(downloaded.json())
            expected = {"cartons": 800, "skus": 20, "crew": 4, "special_handling": True,
                        **{k: str(v) for k, v in independent_workload(800, 20, 4, True).items()}}
            require(brief["estimate"] == expected, "Wrong independent Maxwell workload result")
            require(brief["source_revision"] == REVISION and brief["case"] == content
                    and brief["scope"] == "SYNTHETIC_ONLY" and brief["operation"] == "unstuff"
                    and brief["container_size"] == "40ft" and brief["commercial_quote"] is False
                    and brief["crew_dispatch"] is False, "Wrong Maxwell scope")
            receipt = brief["receipt"]
            require(validate_receipt(receipt)["verdict"] == "VALID", "Maxwell receipt invalid")
            require(receipt["envelope"]["verification"]["state"] == "PARTIAL", "Receipt overstated")
            observations = receipt["envelope"]["observations"]
            require(any(o.get("value", {}).get("revision") == REVISION
                        and expected in o.get("value", {}).get("rows", []) for o in observations),
                    "Maxwell receipt not bound to the result")
            altered = deepcopy(receipt)
            altered["envelope"]["observations"][0]["value"]["rows"][0]["crew"] += 1
            require(validate_receipt(altered)["verdict"] == "INVALID", "Receipt tampering accepted")
            require(qualification_count == 1, "Duplicate fixture computation")
        else:
            require(downloaded.json() == hashlib.sha256(content.encode()).hexdigest(), "Wrong mission result")
        require(
            client.get(f"/interface/v1/tasks/{task_id}", headers=foreign).status_code == 404,
            "Cross-client task disclosed",
        )
        require(
            client.get(f"/interface/v1/artifacts/{artifact_id}", headers=foreign).status_code == 404,
            "Cross-client artifact disclosed",
        )
        if not maxwell:
            await qualify_tls_replay(app, sdk_python, headers, foreign, content, key,
                                     task_id, artifact_id, hashlib.sha256(downloaded.content).hexdigest())
        if variable:
            # Preserve only the exact already-submitted canonical bodies in
            # the parent test oracle. No fixture cache is passed to the backend.
            recovery_policies = os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"]
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

            signer = Ed25519PrivateKey.generate()
            recovery_public_key = signer.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
            recovery_signature_grants = {}
            recovery_missions = []
            for mission_key, mission_task, mission_artifact, original_request in (
                    (key, task_id, artifact_id, first_request),
                    ("fixture-two", second["task_id"], second_id, second_request)):
                raw = client.get(f"/interface/v1/artifacts/{mission_artifact}", headers=headers)
                require(raw.status_code == 200, "Recovery oracle artifact missing")
                grant_id = "recovery-" + mission_key
                signed_wire, grant = sign_recovery_artifact(
                    raw.content, mission_task, mission_artifact, original_request, signer, grant_id)
                recovery_signature_grants[grant_id] = grant
                recovery_missions.append({
                    "signed_wire": signed_wire,
                    "task_id": mission_task, "artifact_id": mission_artifact,
                    "digest": hashlib.sha256(raw.content).hexdigest(),
                    "body": {"objective": "json_format", "context": variable_cache[mission_key][1],
                             "deterministic_operation": "json_format", "idempotency_key": mission_key},
                })
            del signer  # Only public verification material crosses the process boundary.
        policies.pop("mission")
        publish()
        (revoked,) = await run_client([(content, key, 401)])
        require(set(revoked) == {"status"}, "Revoked request disclosed data")

        for filename, table in (("interface.db", "requests"), ("objectives.db", "objectives")):
            with sqlite3.connect(Path(os.environ["ORQEVIA_DATA_DIR"]) / filename) as db:
                count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            require(count == (2 if variable else 1), "Duplicate durable mission")
    if variable:
        # The original TestClient is closed. A clean interpreter imports the
        # canonical backend afresh and uses the same disposable on-disk data.
        child_env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "ORQEVIA_DATA_DIR",
                     "ORQEVIA_COMPUTE_QUEUE_DB", "ORQEVIA_SPINE_TOKEN", "ORQEVIA_OPEN_ACCESS")
                     if k in os.environ}
        child_env["ORQEVIA_INTERFACE_CLIENTS_JSON"] = recovery_policies
        recovery_request = {"parent_pid": os.getpid(), "headers": headers,
                            "foreign": foreign, "missions": recovery_missions,
                            "sdk_python": os.path.abspath(sdk_python),
                            "maxwell_checkout": str(maxwell_checkout),
                            "public_key": recovery_public_key,
                            "signature_grants": recovery_signature_grants}
        for phase in range(2):
            result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--fresh-backend"],
                                    input=json.dumps(recovery_request), text=True, capture_output=True,
                                    env=child_env, timeout=120, check=False)
            require(result.returncode == 0 and "CANONICAL_FRESH_PROCESS_RECOVERY_OK" in result.stdout,
                    "Fresh canonical backend process recovery failed")
            require("SIGNED_ORIGINAL_ARTIFACT_RECOVERY_OK" in result.stdout,
                    "Recovered original signature qualification failed")
            require("FRESH_MCP_WIRE_REPLAY_OK" in result.stdout, "Fresh MCP wire replay qualification failed")
            records = [line.removeprefix("RESTART_ADMISSION_RECORD=") for line in result.stdout.splitlines()
                       if line.startswith("RESTART_ADMISSION_RECORD=")]
            require(len(records) == 1, "Missing unique restart admission evidence")
            record = json.loads(records[0])
            if phase == 0:
                recovery_request["admission_record"] = record
            else:
                require(record == recovery_request["admission_record"], "Second restart changed admitted mission")
    print(
        json.dumps(
            {
                "scope": ("ISOLATED_MCP_MAXWELL_VARIABLE_PLAN" if variable else "ISOLATED_MCP_MAXWELL_PLANNING_BRIEF" if maxwell else "ISOLATED_MCP_WIRE_CANONICAL_DETERMINISTIC_MISSION"),
                **({"maxwell_revision": brief["source_revision"], "rows": brief["rows"],
                    "recommended_crew": brief["recommended_crew"], "infeasible_abstention": True,
                    "negative_inputs_denied": len(invalid_requests), "fixture_budget_denied": True,
                    "receipt_integrity": "VALID", "receipt_verification": "PARTIAL_UNSIGNED",
                    "tampered_receipt_denied": True, "commercial_acceptance": False,
                    "fixture_computations": qualification_count + 1, "canonical_fresh_process_recovery": True,
                    "signed_original_artifacts_recovered": 2, "signature_verifier": "Python Ed25519",
                     "signature_scope": "DISPOSABLE_PARENT_TEST_ORACLE", "external_issuer_trust": False,
                     "mcp_fixture_cache_restart_verified": False,
                     "fresh_mcp_wire_replay_only_phase": True, "bounded_restart_admission": True,
                     "second_restart_admission_replay": True, "restart_admission_computations": 1,
                     "restart_persistent_fixture_cap": 3} if variable else
                   {"maxwell_revision": brief["source_revision"], "estimate": brief["estimate"],
                    "receipt_integrity": "VALID", "tampered_receipt_denied": True,
                    "receipt_verification": "PARTIAL_UNSIGNED", "commercial_acceptance": False,
                    "fixture_computations": qualification_count} if maxwell else {}),
                **({"guarded_mission_adapter": True, "adapter_authorization_denials": True,
                    "loopback_tls_adapter_replay": True, "tls_certificate_and_hostname_verified": True,
                    "tls_untrusted_and_wrong_hostname_denied": True, "tls_revocation_denied": True,
                    "tls_listener_closed": True, "tls_trust_scope": "DISPOSABLE_SELF_SIGNED",
                    "external_mcp_tls": False} if not maxwell else {}),
                "protocol": "2025-11-25",
                "mission_count": 3 if variable else 1,
                "model_calls": 0,
                "subprocess_restart_replay": True,
                "modified_replay_denied": True,
                "invalid_input_denied": True,
                "artifact_digest_verified": True,
                "independent_result_verified": True,
                "foreign_access_denied": True,
                "revoked_replay_denied": True,
                "production": False,
            }
        )
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--fresh-backend"]:
        directory = Path(os.environ.get("ORQEVIA_DATA_DIR", "")).resolve()
        require(directory.name.startswith("orqevia-mcp-mission-")
                and (directory / "interface.db").is_file()
                and (directory / "objectives.db").is_file()
                and os.environ.get("ORQEVIA_OPEN_ACCESS") == "0",
                "Fresh backend requires disposable guarded mission data")
        sys.path.insert(0, str(ROOT))
        verify_fresh_backend()
    elif len(sys.argv) == 3 and sys.argv[1] in {"--serve", "--serve-maxwell", "--serve-variable"}:
        serve(int(sys.argv[2]), maxwell=sys.argv[1] == "--serve-maxwell", variable=sys.argv[1] == "--serve-variable")
    elif ((len(sys.argv) == 3 and sys.argv[1] in {"--probe", "--native-guarded-probe"})
          or (len(sys.argv) == 4 and sys.argv[1] in {"--maxwell-probe", "--variable-probe"})):
        with tempfile.TemporaryDirectory(prefix="orqevia-mcp-mission-") as directory:
            os.environ.update(
                {
                    "ORQEVIA_DATA_DIR": directory,
                    "ORQEVIA_COMPUTE_QUEUE_DB": str(Path(directory) / "queue.db"),
                    "ORQEVIA_SPINE_TOKEN": secrets.token_urlsafe(32),
                    "ORQEVIA_OPEN_ACCESS": "0",
                }
            )
            sys.path.insert(0, str(ROOT))
            if sys.argv[1] == "--native-guarded-probe":
                asyncio.run(qualify_native_guarded_mission(sys.argv[2]))
            else:
                asyncio.run(probe(sys.argv[2], Path(sys.argv[3]).resolve() if len(sys.argv) == 4 else None, variable=sys.argv[1] == "--variable-probe"))
    else:
        raise SystemExit("Use the isolated qualification entrypoint only.")
