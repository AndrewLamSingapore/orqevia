from pathlib import Path

from app.agent_runtime import AgentAuthorityRuntime
from app.orchestration import has_consequential_intent


INTENT = "Analyze the ORQEVIA runtime authority architecture and identify one read-only operational integrity check for its governed agent path."
CONTEXT = "Local verification only. Reasoning and inspection only."


def test_demo_intent_is_non_consequential():
    assert has_consequential_intent(INTENT, CONTEXT) is False


def test_demo_routes_through_engineering_architecture_agent(tmp_path):
    runtime = AgentAuthorityRuntime(tmp_path / "authority.db")
    assert runtime.resolve_path("engineering", INTENT) == ["a16"]


def test_obsolete_live_demo_entrypoints_are_retired():
    root = Path(__file__).resolve().parents[1]
    assert not (root / "scripts" / "run-governed-demo.ps1").exists()
    assert not (root / "scripts" / "RUN_GOVERNED_DEMO.cmd").exists()
