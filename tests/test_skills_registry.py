from __future__ import annotations

import json
import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "skills" / "manifest.json"


def _manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def test_manifest_schema_and_status():
    manifest = _manifest()
    assert manifest["schema_version"] == "1.0"
    assert manifest["status"] == "QUALIFIED"
    assert manifest["activation"] == "advisory_only"


def test_every_skill_is_qualified_and_versioned():
    manifest = _manifest()
    assert len(manifest["skills"]) == 13
    for skill in manifest["skills"]:
        assert re.fullmatch(r"\d+\.\d+\.\d+", skill["version"])
        assert skill["owner_agents"]
        assert skill["status"] == "QUALIFIED"
        assert skill["qualified"] is True


def test_every_skill_has_a_skill_package():
    manifest = _manifest()
    for skill in manifest["skills"]:
        package = REPO_ROOT / "skills" / skill["id"] / "SKILL.md"
        assert package.is_file(), skill["id"]
        text = package.read_text(encoding="utf-8")
        assert f"id: {skill['id']}" in text
        assert f"version: {skill['version']}" in text


def _assert_acyclic_dependencies(skills):
    graph = {skill["id"]: skill["dependencies"] for skill in skills}
    assert len(graph) == len(skills), "duplicate skill ID"
    for dependencies in graph.values():
        assert set(dependencies) <= graph.keys(), "unknown dependency"

    active = set()
    visited = set()

    def visit(skill_id):
        assert skill_id not in active, f"dependency cycle at {skill_id}"
        if skill_id in visited:
            return
        active.add(skill_id)
        for dependency in graph[skill_id]:
            visit(dependency)
        active.remove(skill_id)
        visited.add(skill_id)

    for skill_id in graph:
        visit(skill_id)


def test_dependencies_resolve_without_cycles_or_self_reference():
    _assert_acyclic_dependencies(_manifest()["skills"])


def test_dependency_validation_rejects_invalid_graphs():
    import pytest

    for skills in (
        [{"id": "a", "dependencies": ["a"]}],
        [{"id": "a", "dependencies": ["b"]}, {"id": "b", "dependencies": ["a"]}],
        [{"id": "a", "dependencies": ["missing"]}],
        [{"id": "a", "dependencies": []}, {"id": "a", "dependencies": []}],
    ):
        with pytest.raises(AssertionError):
            _assert_acyclic_dependencies(skills)


def test_dependency_validation_accepts_shared_dependencies():
    _assert_acyclic_dependencies(
        [
            {"id": "a", "dependencies": ["b", "c"]},
            {"id": "b", "dependencies": ["c"]},
            {"id": "c", "dependencies": []},
        ]
    )
