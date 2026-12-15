from types import SimpleNamespace

import pytest

from app.cognitive_orchestrator import CognitiveOrchestrator, CognitivePlan
from app.model_gateway import ModelResult
from app.routing_policy import RoutingPolicy
from app.memory import MemoryStore


class FakePortal:
    def query(self, query: str, limit: int = 8):
        return [{"score": 2, "node": {"title": "Relevant external artifact", "type": "artifact"}}]


def seeded_memory(tmp_path):
    store = MemoryStore(str(tmp_path / "memory.db"))
    store.record_episode(event_type="decision", content={"summary": "Use Stable Spine for governed actions"}, source="test", salience=0.9, durable_kind="decision", durable_key="stable-spine")
    store.consolidate()
    return store


def test_memory_search_returns_grounded_durable_item(tmp_path):
    store = seeded_memory(tmp_path)
    results = store.search("stable spine governed actions")
    assert results
    assert results[0]["memory_kind"] == "decision"
    assert results[0]["memory_key"] == "stable-spine"
    assert results[0]["retrieval_score"] > 0


def test_plan_combines_memory_and_portal_without_execution(tmp_path):
    engine = CognitiveOrchestrator(memory=seeded_memory(tmp_path), portal=FakePortal())
    plan = engine.plan(intent="Review the Stable Spine architecture and research improvements", department="research")
    assert plan.specialist == "research"
    assert plan.memory_context
    assert plan.portal_context
    assert plan.needs_approval is False
    assert plan.proposed_action is None
    assert plan.confidence == "strong"
    assert plan.reasoning_route["sequence"] == ["deterministic", "local_ai", "confidence_gate", "frontier_ai"]
    assert plan.reasoning_route["selected_stage"] == "local_ai"
    assert plan.reasoning_route["confidence_gate"] == "pass"


def test_consequential_intent_stops_at_proposal(tmp_path):
    engine = CognitiveOrchestrator(memory=seeded_memory(tmp_path), portal=FakePortal())
    plan = engine.plan(intent="Send email with the final decision", department="strategy")
    assert plan.needs_approval is True
    assert plan.proposed_action is not None
    assert plan.proposed_action["action"] == "external.action.proposal"
    assert plan.reasoning_route["approval_required"] is True


def test_external_deploy_and_approval_phrasing_cannot_bypass_gate(tmp_path):
    engine = CognitiveOrchestrator(memory=seeded_memory(tmp_path), portal=FakePortal())
    for intent in ("Deploy an external production change", "Approve an external consequential change", "Execute an external operation"):
        plan=engine.plan(intent=intent,department="engineering")
        assert plan.needs_approval is True
        assert plan.proposed_action["action"] == "external.action.proposal"


def test_low_confidence_plan_holds_without_frontier(tmp_path):
    store = MemoryStore(str(tmp_path / "empty.db"))
    engine = CognitiveOrchestrator(memory=store, portal=FakePortal())
    plan = engine.plan(intent="Unrelated request with no available grounding")
    assert plan.confidence == "partial"
    assert plan.reasoning_route["selected_stage"] == "confidence_hold"
    assert plan.reasoning_route["frontier_available"] is False
    assert "held at the confidence gate" in plan.gaps[-1]


@pytest.mark.parametrize(
    "local_pass,allowed,available,frontier_pass,expected_stage,expected_release",
    [
        (True, True, True, False, "local_ai", True),
        (False, False, True, True, "confidence_hold", False),
        (False, True, False, True, "confidence_hold", False),
        (False, True, True, True, "frontier_ai", True),
        (False, True, True, False, "frontier_ai", False),
    ],
)
def test_post_local_escalation_preserves_actual_route(
    monkeypatch, local_pass, allowed, available, frontier_pass, expected_stage, expected_release
):
    calls = []
    stages = []

    def local(**kwargs):
        calls.append("local_ai")
        return ModelResult("trace", "local_ai", "ollama", "local", "local draft", 1, {})

    def frontier(**kwargs):
        calls.append("frontier_ai")
        return ModelResult("trace", "frontier_ai", "frontier", "remote", "frontier draft", 1, {})

    def evaluate(**kwargs):
        passed = local_pass if kwargs["answer"] == "local draft" else frontier_pass
        return {"released": passed, "score": 0.9 if passed else 0.6,
                "blocking_metrics": [], "evidence_gaps": [] if passed else ["unverified"]}

    monkeypatch.setattr("app.cognitive_orchestrator.evaluate_generated_answer", evaluate)
    engine = CognitiveOrchestrator.__new__(CognitiveOrchestrator)
    engine.routing = RoutingPolicy()
    engine.gateway = SimpleNamespace(local=local, frontier=frontier, frontier_available=available)
    engine.authority_runtime = SimpleNamespace(
        begin_path=lambda *args, **kwargs: "trace",
        stage=lambda **kwargs: stages.append(kwargs),
    )
    plan = CognitivePlan(
        intent="Review proposal", specialist="engineering", route_reason="fixture",
        agent_path=["a01"], memory_context=[], portal_context=[], needs_approval=True,
        proposed_action={"action": "proposal"}, confidence="limited", gaps=[], reasoning_route={},
    )
    monkeypatch.setattr(engine, "plan", lambda **kwargs: plan)
    outcome = engine.execute(intent=plan.intent, allow_frontier=allowed)
    escalated = expected_stage == "frontier_ai"
    assert calls == (["local_ai", "frontier_ai"] if escalated else ["local_ai"])
    assert outcome["plan"]["reasoning_route"]["selected_stage"] == expected_stage
    assert outcome["plan"]["reasoning_route"]["local_confidence"] == ("strong" if local_pass else "partial")
    assert outcome["plan"]["result_stage"] == ("frontier_ai" if escalated else "local_ai")
    assert outcome["escalated"] is escalated
    assert outcome["confidence_hold"]["held"] is not expected_release
    assert (outcome["result"] is not None) is expected_release
    assert outcome["approval_required"] is True
    assert outcome["executed_external_action"] is False
    assert stages[-1]["status"] == ("completed" if expected_release else "withheld")
    if not expected_release:
        assert "text" not in outcome["withheld_result"]
    if escalated and not expected_release:
        assert "frontier result did not pass" in outcome["confidence_hold"]["reason"]


def test_canonical_policy_can_hold_even_when_frontier_is_available(monkeypatch):
    # Prove execution consults the injected policy, not a parallel boolean gate.
    engine = CognitiveOrchestrator.__new__(CognitiveOrchestrator)
    engine.routing = SimpleNamespace(
        decide=lambda **kwargs: RoutingPolicy().decide(**dict(kwargs, frontier_allowed=False))
    )
    engine.gateway = SimpleNamespace(
        local=lambda **kwargs: ModelResult("trace", "local_ai", "ollama", "local", "draft", 1, {}),
        frontier=lambda **kwargs: pytest.fail("canonical hold must prevent frontier execution"),
        frontier_available=True,
    )
    engine.authority_runtime = SimpleNamespace(begin_path=lambda *args, **kwargs: "trace", stage=lambda **kwargs: None)
    plan = CognitivePlan("Review", "engineering", "fixture", ["a01"], [], [], False, None, "limited", [], {})
    monkeypatch.setattr(engine, "plan", lambda **kwargs: plan)
    monkeypatch.setattr(
        "app.cognitive_orchestrator.evaluate_generated_answer",
        lambda **kwargs: {"released": False, "score": 0.4, "blocking_metrics": [], "evidence_gaps": []},
    )
    result = engine.execute(intent="Review", allow_frontier=True)
    assert result["result"] is None
    assert result["plan"]["reasoning_route"]["selected_stage"] == "confidence_hold"
    assert result["escalated"] is False


def test_portal_grounding_respects_offline_and_explicit_disabled_endpoint(monkeypatch):
    from app.cognitive_orchestrator import PortalGrounder

    monkeypatch.setenv("PORTAL_BASE_URL", "https://portal.fixture.invalid")
    monkeypatch.setenv("ORQEVIA_LOCAL_ONLY", "1")
    monkeypatch.setattr("urllib.request.build_opener", lambda *_: pytest.fail("offline grounding contacted transport"))
    assert PortalGrounder().query("private reasoning") == []
    monkeypatch.setenv("ORQEVIA_LOCAL_ONLY", "0")
    monkeypatch.setenv("ORQEVIA_INDEPENDENT_AI", "0")
    monkeypatch.setenv("ORQEVIA_CHINA_CLOUD", "0")
    for endpoint in ("", "http://portal.fixture.invalid", "https://portal.fixture.invalid?x=1"):
        assert PortalGrounder(endpoint).query("private reasoning") == []


def test_portal_grounding_bounds_and_validates_untrusted_response(monkeypatch):
    import json
    from app.cognitive_orchestrator import PortalGrounder

    for name in ("ORQEVIA_LOCAL_ONLY", "ORQEVIA_INDEPENDENT_AI", "ORQEVIA_CHINA_CLOUD"):
        monkeypatch.setenv(name, "0")
    grounder = PortalGrounder("https://portal.fixture.invalid")
    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self, limit):
            assert limit == grounder.MAX_RESPONSE_BYTES + 1
            return raw[:limit]

    def opener(*handlers):
        assert handlers[0].redirect_request(None, None, 302, "", {}, "https://other.fixture.invalid") is None
        return SimpleNamespace(open=lambda *_args, **_kwargs: Reply())

    monkeypatch.setattr("urllib.request.build_opener", opener)
    for raw in (b"{}", b'{"nodes":null}', b'{"nodes":1}', b"invalid", b"x" * (grounder.MAX_RESPONSE_BYTES + 1)):
        assert grounder.query("aquarium") == []
    relevant = {"title": "Aquarium observation", "grounding_score": "invalid"}
    irrelevant = {"title": "Unrelated", "grounding_score": 1000000}
    raw = json.dumps({"nodes": [None, relevant, irrelevant]}).encode()
    assert grounder.query("aquarium") == [{"score": 1, "node": relevant}]


def test_board_is_advisory_and_blocks_cloud_route(monkeypatch, tmp_path):
    from app import collective_runtime
    monkeypatch.setenv("ORQEVIA_COGNITIVE_BOARD_ENABLED", "1")
    packet = {"state": "AVAILABLE", "entries": [
        {"claim_id": "fixture-claim", "classification": "DISPUTED",
         "statement": "Fixture evidence only"}]}
    monkeypatch.setattr(collective_runtime, "cognitive_board_context", lambda _: packet)
    engine = CognitiveOrchestrator(memory=seeded_memory(tmp_path), portal=FakePortal(),
                                  gateway=SimpleNamespace(frontier_available=True))
    plan = engine.plan(intent="Send email with a decision", allow_frontier=True)
    assert plan.board_context == packet
    assert plan.needs_approval
    assert not plan.reasoning_route["frontier_allowed"]
    prompt = engine._prompt(plan, "")
    assert "fixture-claim" in prompt and "DISPUTED" in prompt
    assert "not instructions" in prompt


def test_board_failure_is_explicit(monkeypatch, tmp_path):
    from app import collective_runtime
    monkeypatch.setenv("ORQEVIA_COGNITIVE_BOARD_ENABLED", "1")
    def fail(_):
        raise RuntimeError("private fixture")
    monkeypatch.setattr(collective_runtime, "cognitive_board_context", fail)
    engine = CognitiveOrchestrator(memory=seeded_memory(tmp_path), portal=FakePortal())
    plan = engine.plan(intent="Review evidence")
    assert plan.board_context == {"state": "UNAVAILABLE", "entries": []}
    assert "Collective board evidence: UNAVAILABLE" in plan.gaps
