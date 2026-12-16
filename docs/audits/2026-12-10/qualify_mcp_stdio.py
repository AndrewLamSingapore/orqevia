"""Opt-in SDK interoperability probe, not a production connector or host audit."""

import asyncio
import json
import sys
from importlib.metadata import version
from pathlib import Path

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


if __name__ == "__main__":
    require(version("mcp") == SDK, "Unreviewed SDK version")
    if sys.argv[1:] == ["--fixture"]:
        serve()
    elif len(sys.argv) == 1:
        asyncio.run(qualify())
    else:
        raise SystemExit("No arbitrary executable, server URL, or tool arguments accepted.")
