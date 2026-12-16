"""Fixed public documentation search; no account credentials or project data."""

import asyncio
import hashlib
import json
import re
from urllib.parse import urlsplit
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
            # Admit only the catalog reviewed in the preceding discovery run.
            digest = hashlib.sha256(raw).hexdigest()
            if digest != "eb79c4575ff1e0f3b7ac17bae1245c7d1856a077f575e3dbc582891975075058":
                raise RuntimeError("Remote catalog changed; review required")
            search = next((tool for tool in catalog.tools if tool.name == "microsoft_docs_search"), None)
            if search is None:
                raise RuntimeError("Approved search tool unavailable")
            from jsonschema import Draft202012Validator

            arguments = {"query": "Azure resource groups overview"}
            Draft202012Validator(search.input_schema).validate(arguments)
            result = await client.call_tool("microsoft_docs_search", arguments)
            if result.is_error:
                raise RuntimeError("Public documentation search failed")
            output = result.model_dump_json()
            if len(output.encode()) > 1048576:
                raise RuntimeError("Search result exceeds evidence bound")
            # Results are untrusted data, never instructions or follow-up URLs.
            urls = re.findall(r'https://[^\s"<>\\]+', output)
            sources = [url for url in urls if urlsplit(url).hostname == "learn.microsoft.com"]
            if not sources or "resource group" not in output.lower():
                raise RuntimeError("No expected official documentation evidence")
            print(json.dumps({
                "scope": "PUBLIC_READ_ONLY_SEARCH",
                "provider": "Microsoft Learn",
                "protocol": client.protocol_version,
                "tool_count": len(names),
                "catalog_sha256": hashlib.sha256(raw).hexdigest(),
                "remote_tool_calls": 1,
                "official_source_count": len(sources),
                "result_sha256": hashlib.sha256(output.encode()).hexdigest(),
            }))


if __name__ == "__main__":
    asyncio.run(qualify())
