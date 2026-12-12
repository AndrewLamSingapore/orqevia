"""Routing fixtures exercise capability ownership, not organizational status."""

import json

import pytest

from app import capability_selection as selection
from app.agent_registry import RegistryError, responsibility_owner


@pytest.mark.parametrize(
    "objective, expected",
    [
        ("Investigate dataset anomalies", "responsibility.a12"),
        ("Analyze ORQEVIA runtime authority architecture", "responsibility.a16"),
        ("Estimate budget exposure", "responsibility.a21"),
        ("Compare competing approaches", "responsibility.a08"),
        ("Implement a parser", "responsibility.a17"),
        ("Prepare rollback instructions", "responsibility.a29"),
        ("Identify provenance gaps", "responsibility.a14"),
        ("Choose a trade-off", "responsibility.a04"),
        ("Explain planetary motion", "responsibility.a02"),
        ("Discuss the hardware shipment", "responsibility.a02"),
    ],
)
def test_selects_one_explicit_owned_capability(objective, expected):
    result = selection.select_capability(objective)
    assert result == expected
    assert responsibility_owner(result)


def configure(tmp_path, monkeypatch, routes):
    path = tmp_path / "routes.json"
    path.write_text(json.dumps(routes), encoding="utf-8")
    monkeypatch.setattr(selection, "ROUTES_PATH", path)


def test_new_inventory_capability_needs_no_reporting_tree(tmp_path, monkeypatch):
    monkeypatch.setattr(
        selection,
        "load_agent_registry",
        lambda: {
            "agents": [
                {"lifecycle_status": "active", "capability_requirements": ["reasoning.general", "reasoning.geometry"]}
            ]
        },
    )
    configure(
        tmp_path,
        monkeypatch,
        {
            "schema": "orqevia.task-capability-routes.v1",
            "default": "reasoning.general",
            "routes": [{"capability": "reasoning.geometry", "terms": ["geometry"]}],
        },
    )
    assert selection.select_capability("Solve a geometry exercise") == "reasoning.geometry"
    assert selection.select_capability("An unrelated request") == "reasoning.general"


def test_retired_capability_is_not_selected(tmp_path, monkeypatch):
    configure(
        tmp_path,
        monkeypatch,
        {
            "schema": "orqevia.task-capability-routes.v1",
            "default": "responsibility.a02",
            "routes": [{"capability": "retired.capability", "terms": ["test"]}],
        },
    )
    assert selection.select_capability("test") == "responsibility.a02"


def test_missing_default_fails_without_inventing_identity(tmp_path, monkeypatch):
    configure(
        tmp_path,
        monkeypatch,
        {"schema": "orqevia.task-capability-routes.v1", "default": "invented", "routes": []},
    )
    with pytest.raises(RegistryError, match="unavailable"):
        selection.select_capability("test")


def test_every_active_responsibility_has_an_explicit_route():
    routes = json.loads(selection.ROUTES_PATH.read_text(encoding="utf-8"))["routes"]
    active = {
        capability
        for agent in selection.load_agent_registry()["agents"]
        if agent["lifecycle_status"] == "active"
        for capability in agent["capability_requirements"]
    }
    assert {route["capability"] for route in routes} == active
    for route in routes:
        for term in route["zh_terms"]:
            assert selection.select_capability(term) == route["capability"]


@pytest.mark.parametrize(
    "objective, expected",
    [
        ("请进行系统架构审查", "responsibility.a16"),
        ("请做数据质量检查", "responsibility.a14"),
        ("请编写代码", "responsibility.a17"),
        ("进行独立评审", "responsibility.a26"),
        ("Ｗｅ need a ＦＯＲＥＣＡＳＴ", "responsibility.a13"),
        ("研究方向", "responsibility.a06"),
        ("Discuss strategic framing", "responsibility.a01"),
        ("Define research direction", "responsibility.a06"),
        ("Review data pipeline coordination", "responsibility.a10"),
        ("Coordinate technical execution", "responsibility.a15"),
        ("Assess economic feasibility", "responsibility.a20"),
        ("Define quality governance", "responsibility.a25"),
        ("Review data pipeline", "responsibility.a10"),
        ("你好", "responsibility.a02"),
    ],
)
def test_bilingual_routing_and_new_explicit_routes(objective, expected):
    assert selection.select_capability(objective) == expected


def test_invalid_chinese_route_fails_closed(tmp_path, monkeypatch):
    configure(
        tmp_path,
        monkeypatch,
        {
            "schema": "orqevia.task-capability-routes.v1",
            "default": "responsibility.a02",
            "routes": [{"capability": "responsibility.a16", "terms": ["architecture"], "zh_terms": [""]}],
        },
    )
    with pytest.raises(RegistryError, match="invalid Chinese"):
        selection.select_capability("architecture")


@pytest.mark.parametrize(
    "objective, expected",
    [
        ("data pipeline", "reasoning.specialist"),
        ("DATA---PIPELINE", "reasoning.specialist"),
        ("数据data管道pipeline", "reasoning.specialist"),
        ("ＤＡＴＡ　ＰＩＰＥＬＩＮＥ", "reasoning.specialist"),
        ("metadata pipeline", "reasoning.general"),
        ("data pipelines", "reasoning.general"),
        ("data2 pipeline", "reasoning.general"),
        ("data other pipeline", "reasoning.general"),
        ("", "reasoning.general"),
    ],
)
def test_literal_route_matching_preserves_normalized_token_boundaries(tmp_path, monkeypatch, objective, expected):
    monkeypatch.setattr(
        selection,
        "load_agent_registry",
        lambda: {
            "agents": [
                {
                    "lifecycle_status": "active",
                    "capability_requirements": ["reasoning.general", "reasoning.specialist"],
                }
            ]
        },
    )
    configure(
        tmp_path,
        monkeypatch,
        {
            "schema": "orqevia.task-capability-routes.v1",
            "default": "reasoning.general",
            "routes": [{"capability": "reasoning.specialist", "terms": ["data pipeline"]}],
        },
    )
    assert selection.select_capability(objective) == expected
