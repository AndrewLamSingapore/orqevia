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


def serve(fd):
    from mcp.server import MCPServer

    require(version("mcp") == "2.3.0", "Unreviewed SDK version")
    require(not os.getenv("ORQEVIA_SPINE_TOKEN"), "Unexpected inherited owner credential")
    with socket.socket(fileno=fd) as channel:
        channel.settimeout(10)
        with channel.makefile("rwb") as wire:
            server = MCPServer("orqevia-restricted-mission-fixture")

            @server.tool()
            def submit_sha256_mission(content: str, idempotency_key: str) -> dict[str, Any]:
                """Submit bounded synthetic text for a local SHA-256 mission. No automatic retry."""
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

            server.run(transport="stdio")


async def probe(sdk_python):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app import interface_contract as contract, open_access
    from app.interface_client_checks import scope_is_current

    require(not open_access.enabled(), "Guarded mode required")
    token = secrets.token_urlsafe(32)
    other = secrets.token_urlsafe(32)
    policies = {
        name: {
            "token_sha256": hashlib.sha256(value.encode()).hexdigest(),
            "expires_at": time.time() + 120,
            "capabilities": ["mcp.mission.sha256", "objective.submit", "task.read", "artifact.read"],
            "data_classification": "LOCAL_ONLY",
            "max_cost_usd": 0,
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

    with TestClient(app, base_url="https://testserver") as client:

        def forward(message):
            # The channel binds one server-selected principal. No identity,
            # endpoint, operation, cost, or general objective comes from the SDK.
            if not isinstance(message, dict) or set(message) != {"content", "idempotency_key"}:
                return {"status": 422}
            if not validate(message["content"], message["idempotency_key"]):
                return {"status": 422}
            if open_access.enabled():
                return {"status": 403}
            try:
                principal = contract.node.client_identity("mission", headers["Authorization"], "mcp.mission.sha256")
                policy = contract.node.client_policy(principal)
                if (
                    not scope_is_current(policy, "mcp.mission.sha256")
                    or not scope_is_current(policy, "objective.submit")
                    or policy.get("data_classification") != "LOCAL_ONLY"
                    or policy.get("max_cost_usd") != 0
                ):
                    return {"status": 403}
            except HTTPException as exc:
                return {"status": exc.status_code}
            response = client.post(
                "/interface/v1/objectives",
                headers=headers,
                json={
                    "objective": "sha256",
                    "context": message["content"],
                    "deterministic_operation": "sha256",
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
            parent, child = socket.socketpair()
            try:
                process = await asyncio.create_subprocess_exec(
                    sdk_python,
                    "-I",
                    str(Path(__file__).resolve()),
                    "--serve",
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
                        [tool["name"] for tool in listing["tools"]] == ["submit_sha256_mission"],
                        "Unexpected mission authority",
                    )
                    for content, key, status in operations:
                        result = await call(
                            "tools/call",
                            {
                                "name": "submit_sha256_mission",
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

        content, key = "orqevia-mcp-canonical-mission", "fixture-one"
        first, changed, invalid = await run_client(
            [
                (content, key, 202),
                ("modified", key, 409),
                ("", "invalid", 422),
            ]
        )
        require(not first["idempotent_replay"], "Initial mission was a replay")
        task_id = first["task_id"]
        (repeated,) = await run_client([(content, key, 202)])
        require(
            repeated["task_id"] == task_id and repeated["idempotent_replay"],
            "Restarted MCP client did not recover original task",
        )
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
        require(downloaded.json() == hashlib.sha256(content.encode()).hexdigest(), "Wrong mission result")
        require(
            client.get(f"/interface/v1/tasks/{task_id}", headers=foreign).status_code == 404,
            "Cross-client task disclosed",
        )
        require(
            client.get(f"/interface/v1/artifacts/{artifact_id}", headers=foreign).status_code == 404,
            "Cross-client artifact disclosed",
        )
        policies.pop("mission")
        publish()
        (revoked,) = await run_client([(content, key, 401)])
        require(set(revoked) == {"status"}, "Revoked request disclosed data")

        for filename, table in (("interface.db", "requests"), ("objectives.db", "objectives")):
            with sqlite3.connect(Path(os.environ["ORQEVIA_DATA_DIR"]) / filename) as db:
                count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            require(count == 1, "Duplicate durable mission")
    print(
        json.dumps(
            {
                "scope": "ISOLATED_MCP_WIRE_CANONICAL_DETERMINISTIC_MISSION",
                "protocol": "2025-11-25",
                "mission_count": 1,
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
    if len(sys.argv) == 3 and sys.argv[1] == "--serve":
        serve(int(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--probe":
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
            asyncio.run(probe(sys.argv[2]))
    else:
        raise SystemExit("Use the isolated qualification entrypoint only.")
