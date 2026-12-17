"""Opt-in SDK interoperability probe, not a production connector or host audit."""

import asyncio
import copy
import json
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

SDK = "2.3.0"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def serve():
    from mcp.server import MCPServer

    server = MCPServer("orqevia-qualification-fixture")

    @server.tool()
    def synthetic_read() -> dict[str, str]:
        """Return a fixed, non-sensitive qualification value."""
        return {"value": "orqevia-mcp-fixture"}

    server.run(transport="stdio")


async def qualify():
    from mcp import Client, MCPError, StdioServerParameters

    observations = []
    for mode, expected in (("auto", "2026-07-28"), ("legacy", "2025-11-25")):
        target = StdioServerParameters(
            command=sys.executable,
            args=["-I", str(Path(__file__).resolve()), "--fixture"],
            encoding_error_handler="strict",
        )
        async with asyncio.timeout(20):
            async with Client(target, mode=mode) as client:
                require(client.protocol_version == expected, "Unexpected negotiated protocol")
                listing = await client.list_tools()
                require([tool.name for tool in listing.tools] == ["synthetic_read"], "Unexpected tool inventory")
                require(not listing.next_cursor, "Unexpected fixture pagination")
                result = await client.call_tool("synthetic_read", {})
                require(not result.is_error, "Fixture returned an error")
                require(result.structured_content == {"value": "orqevia-mcp-fixture"}, "Wrong fixture result")
                # The pinned SDK may express unknown tools as a tool error or
                # a JSON-RPC invalid-parameters error. Neither may succeed.
                try:
                    denied = await client.call_tool("not_registered", {})
                except MCPError as exc:
                    require(exc.error.code == -32602, "Unexpected protocol error")
                else:
                    require(denied.is_error, "Unknown fixture tool unexpectedly succeeded")
                recovered = await client.call_tool("synthetic_read", {})
                require(not recovered.is_error, "Known tool unavailable after denial")
                require(recovered.structured_content == result.structured_content, "Wrong recovery value")
        observations.append(
            {
                "mode": mode,
                "protocol": expected,
                "tool": "synthetic_read",
                "unknown_tool_denied": True,
                "read_after_denial": True,
            }
        )
    print(json.dumps({"scope": "ISOLATED_SYNTHETIC_STDIO_ONLY", "sdk": SDK, "observations": observations}))



def execution_imports():
    # -I excludes the working directory; import only from this reviewed checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from app.evidence_product import validate_receipt
    from scripts.public_execution_lab import execute

    return execute, validate_receipt


def serve_execution():
    from mcp.server import MCPServer

    execute, _ = execution_imports()
    server = MCPServer("orqevia-public-execution-lab")

    @server.tool()
    def calculate_batch_capacity(quantity: str, units_per_batch: str) -> dict[str, Any]:
        """Calculate synthetic batch capacity (decimal strings 1..100000) with an unsigned local receipt. No private execution."""
        return execute(quantity, units_per_batch)

    server.run(transport="stdio")


async def qualify_execution():
    from mcp import Client, MCPError, StdioServerParameters

    _, validate_receipt = execution_imports()
    expected_result = {"quantity": 800, "units_per_batch": 70, "batches": 12, "unused_capacity": 40}
    observations = []
    for mode, protocol in (("auto", "2026-07-28"), ("legacy", "2025-11-25")):
        target = StdioServerParameters(
            command=sys.executable,
            args=["-I", str(Path(__file__).resolve()), "--execution-fixture"],
            encoding_error_handler="strict",
        )
        async with asyncio.timeout(20):
            async with Client(target, mode=mode) as client:
                require(client.protocol_version == protocol, "Unexpected execution protocol")
                listing = await client.list_tools()
                require([tool.name for tool in listing.tools] == ["calculate_batch_capacity"], "Unexpected execution authority")
                require(not listing.next_cursor, "Unexpected tool pagination")
                async def invoke():
                    response = await client.call_tool(
                        "calculate_batch_capacity", {"quantity": "800", "units_per_batch": "70"}
                    )
                    require(not response.is_error, "Synthetic execution failed")
                    data = response.structured_content
                    require(isinstance(data, dict), "Missing structured result")
                    require(data["result"] == expected_result, "Incorrect calculation")
                    receipt = data["receipt"]
                    require(validate_receipt(receipt)["verdict"] == "VALID", "Client receipt check failed")
                    envelope = receipt["envelope"]
                    require(envelope["verification"]["state"] == "PARTIAL", "Overstated verification")
                    require(receipt["signature"] is None, "Unexpected signer")
                    require(len(envelope["observations"]) == 1, "Unexpected evidence inventory")
                    require(envelope["observations"][0]["value"] == expected_result, "Receipt/result mismatch")
                    modified = copy.deepcopy(receipt)
                    modified["envelope"]["observations"][0]["value"]["batches"] += 1
                    require(validate_receipt(modified)["verdict"] == "INVALID", "Client accepted tampered receipt")
                    require(data["ledger_check"]["verdict"] == "VALID", "Server ledger check failed")
                    return envelope["action_id"]

                first = await invoke()
                for tool, arguments in (
                    ("calculate_batch_capacity", {"quantity": "0", "units_per_batch": "70"}),
                    ("calculate_batch_capacity", {"quantity": "100001", "units_per_batch": "70"}),
                    ("not_registered", {}),
                ):
                    try:
                        denied = await client.call_tool(tool, arguments)
                    except MCPError as exc:
                        require(exc.error.code == -32602, "Unexpected protocol error")
                    else:
                        require(denied.is_error, "Invalid or unknown operation succeeded")
                second = await invoke()
                require(first != second, "Independent disposable executions reused an action ID")
        observations.append({
            "mode": mode,
            "protocol": protocol,
            "result": expected_result,
            "client_receipt": "VALID",
            "client_tampered_receipt": "INVALID",
            "server_ledger": "VALID",
            "verification": "PARTIAL_UNSIGNED",
            "invalid_and_unknown_denied": True,
            "recovery": True,
        })
    print(json.dumps({"scope": "ISOLATED_ORQEVIA_SYNTHETIC_EXECUTION_MCP_ONLY",
                      "sdk": SDK, "observations": observations}))


if __name__ == "__main__":
    require(version("mcp") == SDK, "Unreviewed SDK version")
    if sys.argv[1:] == ["--fixture"]:
        serve()
    elif sys.argv[1:] == ["--execution-fixture"]:
        serve_execution()
    elif sys.argv[1:] == ["--execution-probe"]:
        asyncio.run(qualify_execution())
    elif len(sys.argv) == 1:
        asyncio.run(qualify())
    else:
        raise SystemExit("No arbitrary executable, server URL, or tool arguments accepted.")
