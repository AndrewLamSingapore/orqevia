"""Fixed public catalog discovery; no remote tool invocation or account credentials."""

import asyncio
import hashlib
import json
from importlib.metadata import version

ENDPOINT = "https://learn.microsoft.com/api/mcp"


async def qualify():
    from mcp import Client

    if version("mcp") != "2.3.0":
        raise RuntimeError("Unreviewed SDK version")
    async with asyncio.timeout(30):
        async with Client(ENDPOINT, mode="auto") as client:
            catalog = await client.list_tools()
            names = sorted(tool.name for tool in catalog.tools)
            if not names or len(names) > 100 or len(set(names)) != len(names):
                raise RuntimeError("Unexpected public tool inventory")
            if catalog.next_cursor:
                raise RuntimeError("Incomplete catalog; pagination requires review")
            if any(not isinstance(name, str) or len(name) > 256 for name in names):
                raise RuntimeError("Invalid tool name")
            schemas = sorted(
                (tool.model_dump(mode="json") for tool in catalog.tools),
                key=lambda tool: tool["name"],
            )
            raw = json.dumps(schemas, sort_keys=True, separators=(",", ":")).encode()
            if len(raw) > 1048576:
                raise RuntimeError("Catalog exceeds reviewed evidence bound")
            print(json.dumps({
                "scope": "PUBLIC_CATALOG_ONLY",
                "provider": "Microsoft Learn",
                "protocol": client.protocol_version,
                "tool_count": len(names),
                "catalog_sha256": hashlib.sha256(raw).hexdigest(),
                "remote_tool_calls": 0,
            }))


if __name__ == "__main__":
    asyncio.run(qualify())
