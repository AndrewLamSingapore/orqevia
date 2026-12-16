"""Credential-free endpoint preflight; no remote tool calls or OAuth flows."""

import asyncio
import http.client
import json
from urllib.parse import urlsplit

from mcp import Client

# Official provider URLs, not user/model supplied URLs.
PROTECTED = (
    ("GitHub", "https://api.githubcopilot.com/mcp/readonly"),
    ("Supabase", "https://mcp.supabase.com/mcp?read_only=true"),
)
VERCEL = "https://mcp.vercel.com"


def auth_boundary(provider, endpoint):
    url = urlsplit(endpoint)
    connection = http.client.HTTPSConnection(url.hostname, timeout=10)
    body = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                   "clientInfo": {"name": "orqevia-offhost-preflight", "version": "1.0"}},
    })
    try:
        target = url.path + ("?" + url.query if url.query else "")
        connection.request("POST", target, body=body, headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        })
        response = connection.getresponse()
        # No redirects, OAuth discovery, token acquisition or response body processing.
        status = response.status
        challenge = bool(response.getheader("WWW-Authenticate"))
        return {"provider": provider, "http_status": status,
                "authentication_challenge_present": challenge,
                "scope": "UNAUTHENTICATED_HTTP_PREFLIGHT_ONLY",
                "disposition": "AUTH_REQUIRED" if status == 401 and challenge
                else "DENIED" if status == 403 else "REVIEW_REQUIRED",
                "remote_tool_calls": 0}
    finally:
        connection.close()


async def public_catalog():
    async with asyncio.timeout(20):
        async with Client(VERCEL, mode="auto") as client:
            catalog = await client.list_tools()
            names = sorted(tool.name for tool in catalog.tools)
            if not names or len(names) > 100 or len(set(names)) != len(names) or catalog.next_cursor:
                raise RuntimeError("Unexpected or incomplete public catalog")
            return {"provider": "Vercel", "scope": "PUBLIC_CATALOG_ONLY",
                    "protocol": client.protocol_version, "tool_count": len(names),
                    "remote_tool_calls": 0}


async def main():
    records = []
    for provider, endpoint in PROTECTED:
        records.append(await asyncio.to_thread(auth_boundary, provider, endpoint))
    # Discovery is a separate observation, not a claim of account access.
    try:
        records.append(await public_catalog())
    except Exception as exc:
        records.append({"provider": "Vercel", "scope": "PUBLIC_CATALOG_NOT_VERIFIED",
                        "error_type": type(exc).__name__, "remote_tool_calls": 0})
    print(json.dumps({"scope": "CREDENTIAL_FREE_PROVIDER_PREFLIGHT", "observations": records}))
    if any(row.get("disposition") == "REVIEW_REQUIRED" for row in records):
        raise RuntimeError("Unexpected protected endpoint response requires review")


if __name__ == "__main__":
    asyncio.run(main())
