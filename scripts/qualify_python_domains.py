"""Pinned Python domain qualifications; disposable CI only, no live dispatch."""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import ModuleType

from app.evidence_product import EvidenceLedger, action, validate_receipt
from scripts.qualify_maxwell_cognitive_adapter import pinned_bytes

DOMAINS = {
    "velyqua": (
        "cde5deb5177dca40784e3c69d48b3cce8c930015",
        "scripts/portable-aquarium.py",
        "1d524d8d3c2a4bdbf443d90bfd541d9c95a88a15",
    ),
    "portal": (
        "ddfeb37b92b604df0d42c8bdb0d8b5a3ea8405b8",
        "scripts/portable-discovery.py",
        "3850e97471fffebbe5f6904596cf071f0a1cc36d",
    ),
    "living-worlds": (
        "cedc750b9ff199bbd6a6675cdc4329b5b5d6be62",
        "scripts/portable-tabletop.py",
        "4dba98331cd1698ed0fbd93c681149eec6f53960",
    ),
    "genesis": (
        "eded3e39783fc83516d88bacb1449a01eab3d042",
        "labs/evidence/registry.py",
        "ad26ef976ca9a9848797bff68f7196d9cbacd1b8",
    ),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rejects(fn):
    try:
        fn()
    except ValueError:
        return
    raise ValueError("Negative control accepted")


def velyqua(module):
    cases = {
        "baseline": "all_clear",
        "missing": "more_information_needed",
        "stale": "more_information_needed",
        "nitrite": "needs_attention",
        "nitrate": "needs_attention",
    }
    observations = []
    for scenario, state in cases.items():
        out = module.laboratory(scenario, 50, 10)
        require(
            out["synthetic_only"] is True and out["actuation_allowed"] is False and out["model_calls"] == 0,
            "Aquatic authority boundary",
        )
        require(out["recommendation"]["state"] == state, "Aquatic rule mismatch")
        require(out["preview"]["estimatedNitrate"] == (35 if scenario == "nitrate" else 20), "Arithmetic mismatch")
        if scenario in {"missing", "stale"}:
            require(out["recommendation"]["confidence"] == "limited", "Missing evidence promoted")
        observations.append({
            "scenario": scenario, "fictional_volume": 50, "fictional_input": 10,
            "state": out["recommendation"]["state"], "confidence": out["recommendation"]["confidence"],
            "estimatedNitrate": out["preview"]["estimatedNitrate"], "actuation_allowed": False,
        })
    rejects(lambda: module.laboratory("baseline", float("nan"), 10))
    rejects(lambda: module.laboratory("real-tank", 50, 10))
    return {"fixtures": 5, "negative_controls": 2, "scope": "fictional teaching rules only", "observations": observations}


def portal(module):
    observations = []
    for entry, language in (("How can cities reduce water waste?", "en"), ("如何减少城市水资源浪费？", "zh-CN")):
        out = module.artifact(entry, language)
        require(
            out["evidence_level"] == "CONCEPTUAL-INFERENCE"
            and out["sources"] == []
            and out["model_calls"] == 0
            and out["archive_matches"] == 0,
            "Evidence promotion",
        )
        require(
            len(out["hypotheses"]) == 3
            and all(h["performed"] is False and h["falsifier"] and h["experiment"] for h in out["hypotheses"]),
            "Hypothesis controls",
        )
        observations.append({
            "entry": entry, "language": language, "evidence_level": out["evidence_level"],
            "hypotheses": out["hypotheses"], "sources": out["sources"], "model_calls": out["model_calls"],
        })
    rejects(lambda: module.artifact("x", "en"))
    rejects(lambda: module.artifact("synthetic question", "unsupported"))
    return {"fixtures": 2, "negative_controls": 2, "scope": "untested conceptual drafts", "observations": observations}


def living(module):
    journal = {"version": 1, "actions": [{"type": "MOVE", "destination": "lantern-market"}]}
    out = module.replay(journal)
    state = out["state"]
    require(
        state["location"] == "lantern-market"
        and state["revision"] == 1
        and state["actionPoints"] == 2
        and state["seed"] == 17,
        "Replay invariant",
    )
    require(out == module.replay(journal), "Nondeterministic replay")
    rejects(lambda: module.replay({"version": 1, "actions": [{"type": "MOVE", "destination": "old-archive"}]}))
    rejects(lambda: module.replay({"version": 1, "actions": [], "state": {"health": 99}}))
    return {
        "fixtures": 1, "negative_controls": 2, "scope": "local synthetic practice only",
        "observations": [{"journal": journal, "location": state["location"], "revision": state["revision"],
                          "actionPoints": state["actionPoints"], "seed": state["seed"]}],
    }


def genesis(module):
    observations = []
    for height, side, scale in ((146.5, 230.3, 43200), (100, 200, 1000)):
        out = module.experiment(height, side, scale)
        require(
            math.isclose(out["scaled_height_km"], height * scale / 1000)
            and math.isclose(out["scaled_perimeter_km"], 4 * side * scale / 1000),
            "Geometry mismatch",
        )
        require("no inference of intention" in out["interpretation"], "Research claim promoted")
        observations.append({
            "height": height, "side": side, "scale": scale,
            "scaled_height_km": out["scaled_height_km"], "scaled_perimeter_km": out["scaled_perimeter_km"],
            "interpretation": out["interpretation"],
        })
    rejects(lambda: module.experiment(float("nan"), 200, 1000))
    rejects(lambda: module.experiment(0, 200, 1000))
    with sqlite3.connect(":memory:") as db:
        db.executescript(module.SCHEMA)
        try:
            db.execute(
                "INSERT INTO claim VALUES (?,?,?,?,?,?,?)",
                ("c", "test", "missing", "1", "test", "unknown", "unreviewed"),
            )
        except sqlite3.IntegrityError:
            pass
        else:
            raise ValueError("Unlinked claim accepted")
    return {
        "fixtures": 2, "negative_controls": 3, "scope": "exploratory geometry and registry constraints",
        "observations": observations,
    }


CHECKS = {"velyqua": velyqua, "portal": portal, "living-worlds": living, "genesis": genesis}


def qualify(roots):
    require(set(roots) == set(DOMAINS), "Exact domain inventory required")
    results = {}
    with tempfile.TemporaryDirectory(prefix="orqevia-domains-") as directory:
        ledger = EvidenceLedger(Path(directory) / "qualification.sqlite3")
        for domain, (revision, path, blob) in DOMAINS.items():
            source = pinned_bytes(roots[domain] / path, blob)
            name = "_orqevia_qualification_" + domain.replace("-", "_")
            require(name not in sys.modules, "Unexpected module collision")
            module = ModuleType(name)
            module.__file__ = str(roots[domain] / path)
            sys.modules[name] = module
            try:
                exec(compile(source, module.__file__, "exec"), module.__dict__)
                summary = CHECKS[domain](module)
            finally:
                del sys.modules[name]
            namespace = "synthetic.cognitive." + domain
            with action(
                ledger,
                namespace=namespace,
                objective="Pinned Python domain qualification",
                actor={"type": "LOCAL_DEMO", "id": "domain-qualification"},
                authority={"scope": "synthetic.read-only", "source": "disposable-ci-only"},
                idempotency_key=domain + ":create",
            ) as item:
                item.invoke(tool_ref="pinned-python-domain:v1", idempotency_key=domain + ":invoke")
                ref = item.observe(
                    "qualification", {"revision": revision, **summary}, idempotency_key=domain + ":observe"
                )
                item.claim(
                    "Scoped synthetic checks passed",
                    state="CALCULATED",
                    evidence_refs=[ref],
                    idempotency_key=domain + ":claim",
                )
                item.verify("PARTIAL", [ref], idempotency_key=domain + ":verify")
                receipt = item.receipt()
                require(
                    validate_receipt(receipt)["verdict"] == "VALID"
                    and ledger.verify_chain(item.action_id, namespace=namespace)["verdict"] == "VALID",
                    "Receipt or ledger integrity",
                )
                results[domain] = {"revision": revision, **summary, "receipt": receipt}
    return {"status": "SYNTHETIC_ONLY", "domains": results, "execution_authorized": False, "model_invoked": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for domain in DOMAINS:
        parser.add_argument("--" + domain, type=Path, required=True)
    args = vars(parser.parse_args())
    roots = {domain: args[domain.replace("-", "_")] for domain in DOMAINS}
    print(json.dumps(qualify(roots), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
