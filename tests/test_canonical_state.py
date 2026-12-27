"""Current release checks use source integrity instead of historical organizational authority."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from scripts import check_canonical_state, validate_canonical
from scripts.check_canonical_state import component_hash_matches, validate_source, validate_state

ROOT = Path(__file__).resolve().parents[1]


def records():
    return tuple(
        json.loads((ROOT / path).read_text(encoding="utf-8"))
        for path in ("system.manifest.json", "config/agent_registry.json")
    )


def test_source_check_does_not_require_historical_portfolio_or_checkpoint(tmp_path):
    product, _ = records()
    for name in ("system.manifest.json", *(item["path"] for item in product["components"].values())):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    result = validate_source(tmp_path)
    assert result["status"] == "PASS" and result["registry_agents"] == 21
    assert result["scope"] == "SOURCE_INTEGRITY_NOT_DEPLOYMENT"
    assert not (tmp_path / "governance").exists()
    assert not (tmp_path / "STATUS.md").exists()


def test_canonical_integrity_is_checked_once(tmp_path, monkeypatch):
    product, _ = records()
    paths = {item["path"] for item in product["components"].values()}
    for name in {"system.manifest.json", product["configuration_schemas"]["registry"], *paths}:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    checked = []

    def observe(path, expected):
        checked.append(path.relative_to(tmp_path.resolve()).as_posix())
        return component_hash_matches(path, expected)

    monkeypatch.setattr(check_canonical_state, "component_hash_matches", observe)
    monkeypatch.setattr(validate_canonical, "ROOT", tmp_path)
    result = validate_canonical.validate()
    assert result["status"] == "PASS" and result["registry_agents"] == 21
    assert sorted(checked) == sorted(paths)


@pytest.mark.parametrize("mutation", ["duplicate_identity", "duplicate_capability", "empty_inventory", "runtime_claim"])
def test_ambiguous_capabilities_or_runtime_claims_cannot_pass(mutation):
    product, registry = records()
    if mutation == "duplicate_identity":
        registry["agents"][1]["agent_id"] = registry["agents"][0]["agent_id"]
    elif mutation == "duplicate_capability":
        registry["agents"][1]["capability_requirements"] = registry["agents"][0]["capability_requirements"]
    elif mutation == "empty_inventory":
        registry["agents"] = []
    elif mutation == "runtime_claim":
        product["verification_scope"] = "PRODUCTION_VERIFIED"
    with pytest.raises(AssertionError):
        validate_state(product, registry)


def test_current_product_has_no_subordinate_portfolio_authority():
    product, registry = records()
    for name in ("authority_scope", "canonical_operational_source", "ecosystem_release_id", "governance"):
        assert name not in product
    assert validate_state(product, registry)


def test_manifest_path_cannot_escape_source_tree(tmp_path):
    product, registry = records()
    product["components"]["task"]["path"] = "../outside.json"
    for name, value in (("system.manifest.json", product), ("config/agent_registry.json", registry)):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value))
    shutil.copy2(ROOT / "config/agent_registry.json", tmp_path / "config/agent_registry.json")
    shutil.copy2(ROOT / "docs/interface-contract.v1.json", tmp_path / "interface.json")
    product["components"]["interface"]["path"] = "interface.json"
    (tmp_path / "system.manifest.json").write_text(json.dumps(product))
    with pytest.raises(AssertionError, match="within this source tree"):
        validate_source(tmp_path)


def test_component_hash_accepts_checkout_eol_conversion(tmp_path):
    component = tmp_path / "component.json"
    component.write_bytes(b'{\r\n  "ok": true\r\n}\r\n')
    canonical = b'{\n  "ok": true\n}\n'
    assert component_hash_matches(component, hashlib.sha256(canonical).hexdigest())


def test_component_hash_rejects_content_change(tmp_path):
    component = tmp_path / "component.json"
    component.write_bytes(b'{\r\n  "ok": false\r\n}\r\n')
    canonical = b'{\n  "ok": true\n}\n'
    assert not component_hash_matches(component, hashlib.sha256(canonical).hexdigest())


def test_gateway_evolution_preserves_exact_capability_ownership():
    # Baseline: 80ee67263d342bb5c0f339233e2283194e2d4a06.
    # Counts alone cannot detect a substituted identity or reassigned responsibility.
    # A deliberate ownership migration must update this contract after review.
    _, registry = records()
    expected = {
        "a01": {"responsibility.a01"},
        "a02": {"responsibility.a02", "responsibility.a03"},
        "a04": {"responsibility.a04", "responsibility.a08"},
        "a05": {"responsibility.a05", "responsibility.a23"},
        "a06": {"responsibility.a06"},
        "a07": {"responsibility.a07"},
        "a09": {"responsibility.a09"},
        "a10": {"responsibility.a10"},
        "a12": {"responsibility.a11", "responsibility.a12"},
        "a13": {"responsibility.a13"},
        "a14": {"responsibility.a14"},
        "a15": {"responsibility.a15"},
        "a16": {"responsibility.a16"},
        "a17": {"responsibility.a17"},
        "a18": {"responsibility.a18", "responsibility.a27"},
        "a19": {"responsibility.a19"},
        "a20": {"responsibility.a20", "responsibility.a24"},
        "a21": {"responsibility.a21", "responsibility.a22"},
        "a26": {"responsibility.a25", "responsibility.a26"},
        "a28": {"responsibility.a28"},
        "a29": {"responsibility.a29"},
    }
    agents = registry["agents"]
    assert len(agents) == len(expected) == 21
    assert sum(len(agent["capability_requirements"]) for agent in agents) == 29
    actual = {
        agent["agent_id"]: set(agent["capability_requirements"])
        for agent in agents
    }
    assert actual == expected


def test_retired_personality_research_is_not_packaged_into_new_runtime_builds():
    for name in ("Dockerfile", "deploy/Dockerfile.modernization", "scripts/build_source_release.py"):
        source = (ROOT / name).read_text(encoding="utf-8").lower()
        assert "mbti_in_thoughts" not in source
        assert "mbti-in-thoughts" not in source
    # Preserve upstream research provenance outside the active runtime package.
    assert (ROOT / "mbti_in_thoughts/licenses/MBTI-in-Thoughts-LICENSE.txt").is_file()
