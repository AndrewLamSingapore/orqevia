"""Fixed public documentation search; no account credentials or project data."""

import asyncio
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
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
            return {
                "scope": "PUBLIC_READ_ONLY_SEARCH",
                "provider": "Microsoft Learn",
                "protocol": client.protocol_version,
                "tool_count": len(names),
                "catalog_sha256": hashlib.sha256(raw).hexdigest(),
                "remote_tool_calls": 1,
                "official_source_count": len(sources),
                "result_sha256": hashlib.sha256(output.encode()).hexdigest(),
            }


def qualify_dispatch():
    """Exercise the real registry and ledger with a disposable fixture grant."""
    root = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(root))
    from app import agent_registry, open_access
    from app.action_records import action_ledger, close_ledgers
    from app.connector_sdk import ConnectorRegistry, Sink
    from app.sink_guard import SinkGuard

    if open_access.enabled():
        raise RuntimeError("Guarded mode required")
    tool_id = "mcp.microsoft_learn.search"
    actor = "a07"
    task = "isolated-public-documentation-test"
    payload = {"query": "Azure resource groups overview"}
    registry = json.loads(agent_registry.REGISTRY_PATH.read_text(encoding="utf-8"))
    agents = registry["agents"]
    if len(agents) != 21 or any(tool_id in row["tool_eligibility"] for row in agents):
        raise RuntimeError("Canonical eligibility changed; review fixture")
    next(row for row in agents if row["agent_id"] == actor)["tool_eligibility"].append(tool_id)
    attempts = []

    def handler(value):
        if value != payload:
            raise PermissionError("Only the fixed public query is allowed")
        attempts.append(1)
        return asyncio.run(qualify())

    def deny(operation):
        try:
            operation()
        except PermissionError:
            return
        raise RuntimeError("Unauthorized dispatch was not denied")

    with tempfile.TemporaryDirectory(prefix="orqevia-mcp-fixture-") as directory:
        fixture = Path(directory) / "registry.json"
        fixture.write_text(json.dumps(registry), encoding="utf-8")
        with (
            patch.object(agent_registry, "REGISTRY_PATH", fixture),
            patch.dict(os.environ, {"ORQEVIA_DATA_DIR": directory}),
        ):
            agent_registry.load_agent_registry.cache_clear()
            try:
                guard = SinkGuard(
                    lambda intent, value: intent.agent_id == actor and intent.task_id == task and value == payload
                )
                catalog = ConnectorRegistry(sink_guard=guard)
                catalog.register_tool(
                    tool_id,
                    "1.0.0",
                    Sink(
                        "microsoft-learn",
                        "search",
                        "R0",
                        "fixed public documentation query",
                        True,
                        "PUBLIC",
                        tool_id,
                        operation_tags=frozenset({"external_message"}),
                    ),
                    handler,
                )
                denied = 0
                for row in agents:
                    other = row["agent_id"]
                    if other == actor:
                        continue
                    if catalog.discover_for_agent(other)["tools"]:
                        raise RuntimeError("Unqualified actor discovered external tool")
                    deny(lambda: catalog.execute_for_agent(tool_id, "1.0.0", payload, task_id=task, agent_id=other))
                    denied += 1
                deny(lambda: catalog.execute("microsoft-learn", "search", payload, task_id=task, agent_id=actor))
                deny(lambda: catalog.execute_for_agent(tool_id, "9.0.0", payload, task_id=task, agent_id=actor))
                deny(
                    lambda: catalog.execute_for_agent(
                        tool_id, "1.0.0", {"query": "unapproved fixture"}, task_id=task, agent_id=actor
                    )
                )
                deny(
                    lambda: catalog.execute_for_agent(
                        tool_id, "1.0.0", payload, task_id="unapproved-task", agent_id=actor
                    )
                )
                if attempts:
                    raise RuntimeError("Denied action reached remote handler")
                result = catalog.execute_for_agent(tool_id, "1.0.0", payload, task_id=task, agent_id=actor)
                ledger = action_ledger()
                if not ledger.flush():
                    raise RuntimeError("Action evidence not persisted")
                rows = [json.loads(line) for line in ledger.path.read_text(encoding="utf-8").splitlines()]
                completed = [row for row in rows if row["phase"] == "completed"]
                success = [row for row in completed if row["success"]]
                if (
                    len(attempts) != 1
                    or len(success) != 1
                    or len(completed) != denied + 4
                    or success[0]["agent_id"] != actor
                    or success[0]["parameters_summary"]["tool_id"] != tool_id
                ):
                    raise RuntimeError("Unexpected dispatch evidence")
                previous = "0" * 64
                for row in rows:
                    digest = row.pop("sha256")
                    raw = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
                    if row["previous_sha256"] != previous or hashlib.sha256(raw).hexdigest() != digest:
                        raise RuntimeError("Action evidence chain mismatch")
                    previous = digest
                print(
                    json.dumps(
                        {
                            **result,
                            "dispatch_scope": "ISOLATED_FIXTURE_GRANT_NOT_PRODUCTION_AUTH",
                            "fixture_actor": actor,
                            "other_agents_denied": denied,
                            "direct_dispatch_denied": True,
                            "stale_version_denied": True,
                            "unapproved_payload_denied": True,
                            "unapproved_task_denied": True,
                            "persisted_action_records": len(rows),
                            "journal_tail_sha256": previous,
                        }
                    )
                )
            finally:
                agent_registry.load_agent_registry.cache_clear()
                if not close_ledgers():
                    raise RuntimeError("Action ledger failed to close")


if __name__ == "__main__":
    qualify_dispatch()
