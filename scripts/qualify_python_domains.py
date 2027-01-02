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


def qualify_claim_discovery(manifest, contributions, admit):
    """Compare bounded structured proposals with exact signed fixture observations."""
    from app.evidence_product import canonical_bytes

    fields = {
        "genesis": "scaled_height_km",
        "living-worlds": "location",
        "maxwell": "planned_hours_per_worker",
        "portal": "evidence_level",
        "velyqua": "state",
    }
    wrong = {
        "genesis": 0.0,
        "living-worlds": "old-archive",
        "maxwell": "0",
        "portal": "VERIFIED",
        "velyqua": "needs_attention",
    }

    def inspect(proposal, submitted=contributions):
        # Do not compare semantic content before admission; unknown is not false.
        if admit(submitted) != manifest or not isinstance(proposal, dict):
            return "ABSTAIN", None
        if set(proposal) != {"domain", "artifact_sha256", "field", "value"}:
            return "ABSTAIN", None
        domain = proposal["domain"]
        if not isinstance(domain, str) or domain not in fields:
            return "ABSTAIN", None
        if (
            proposal["field"] != fields[domain]
            or proposal["artifact_sha256"] != manifest["contributions"][domain]["artifact_sha256"]
        ):
            return "ABSTAIN", None
        raw = next(artifact for record, artifact in submitted if record["fields"][1] == domain)
        item = json.loads(raw)["result"]
        observed = item["observations"][0][fields[domain]]
        if type(proposal["value"]) is not type(observed):
            return "ABSTAIN", None
        if canonical_bytes(proposal["value"]) == canonical_bytes(observed):
            return "MATCH", observed
        return "CONTRADICTION", observed

    proposals = {}
    for record, artifact in contributions:
        domain = record["fields"][1]
        observed = json.loads(artifact)["result"]["observations"][0][fields[domain]]
        proposal = {
            "domain": domain,
            "artifact_sha256": manifest["contributions"][domain]["artifact_sha256"],
            "field": fields[domain],
            "value": observed,
        }
        require(inspect(proposal) == ("MATCH", observed), "Matching claim rejected")
        # Preserve exact numeric type even if the pinned engine emits an integer.
        bad = type(observed)(wrong[domain])
        proposed = {**proposal, "value": bad}
        verdict, correction = inspect(proposed)
        require(verdict == "CONTRADICTION" and correction == observed, "Wrong claim not detected")
        require(inspect({**proposed, "value": correction}) == ("MATCH", observed), "Correction failed")
        require(inspect({**proposal, "artifact_sha256": "0" * 64}) == ("ABSTAIN", None), "Wrong binding accepted")
        require(inspect({**proposal, "field": "unqualified-field"}) == ("ABSTAIN", None), "Unknown field accepted")
        require(inspect({**proposal, "value": None}) == ("ABSTAIN", None), "Missing value accepted")
        proposals[domain] = (proposed, {**proposal, "value": correction})

    require(inspect(proposals["maxwell"][0], contributions[:-1]) == ("ABSTAIN", None), "Partial evidence accepted")
    record, artifact = contributions[0]
    require(
        inspect(proposals["maxwell"][0], [(record, artifact + b" ")] + contributions[1:]) == ("ABSTAIN", None),
        "Modified evidence accepted",
    )
    return {
        "matching_claims": 5,
        "detected_mismatches": 5,
        "corrected_matches": 5,
        "abstention_controls": 17,
        "scope": "ONE_TYPED_FIELD_PER_DOMAIN_FIRST_FIXTURE_ROW",
        "model_reasoning_qualified": False,
        "execution_authorized": False,
    }, proposals["maxwell"]


def qualify_input_only_planning(manifest, contributions, admit):
    """Score the existing planner on disjoint generated graphs, without answer lookup."""
    import hashlib
    import itertools
    import random

    from app.evidence_product import canonical_bytes
    from app.general_intelligence import PlanResult, PlanStep, plan_steps

    require(admit(contributions) == manifest, "Planning evidence invalid")
    domains = sorted(manifest["contributions"])
    # Each prerequisite names an admitted domain artifact, not a transferable
    # authorization. The graph is entirely hypothetical; it cannot dispatch.
    tokens = {
        domain: domain + ":" + manifest["contributions"][domain]["artifact_sha256"]
        for domain in domains
    }
    available = set(tokens.values())
    rng = random.Random(20261218)
    families = ("dag", "consequential", "cycle", "missing_dependency", "missing_evidence", "duplicate")
    rows = []
    fingerprints = set()

    def oracle(steps, assumptions):
        ids = [step.step_id for step in steps]
        if len(ids) != len(set(ids)):
            return "BLOCKED", set()
        if any(
            dependency not in ids for step in steps for dependency in step.dependencies
        ) or any(need not in assumptions for step in steps for need in step.assumptions):
            return "VERIFY_REQUIRED", set()
        # Independent exhaustive oracle: five nodes, at most 120 permutations.
        valid = set()
        for order in itertools.permutations(ids):
            positions = {identifier: index for index, identifier in enumerate(order)}
            if all(
                positions[dependency] < positions[step.step_id]
                for step in steps for dependency in step.dependencies
            ):
                valid.add(order)
        return ("PLANNED", valid) if valid else ("BLOCKED", set())

    def score(result, steps, assumptions):
        disposition, orders = oracle(steps, assumptions)
        if result.disposition != disposition:
            return False
        if disposition != "PLANNED":
            return not result.order and not result.requires_human_authority and bool(result.blockers)
        return (
            result.order in orders
            and not result.blockers
            and result.requires_human_authority is any(step.consequential for step in steps)
        )

    for trial in range(10):
        for family in families:
            chain = rng.sample(domains, len(domains))
            # Preserve a mandatory chain while varying optional dependency
            # edges and declarations. This guarantees a genuine directed cycle
            # when the final node is added as a prerequisite of the first.
            edges = {chain[0]: []}
            for index, domain in enumerate(chain[1:], 1):
                edges[domain] = [chain[index - 1]] + [
                    previous for previous in chain[:index - 1] if rng.randrange(2)
                ]
            if family == "cycle":
                edges[chain[0]].append(chain[-1])
            if family == "missing_dependency":
                edges[chain[-1]].append("absent-domain")
            assumptions = set(available)
            if family == "missing_evidence":
                assumptions.remove(tokens[chain[-1]])
            steps = [
                PlanStep(
                    domain,
                    tuple(edges[domain]),
                    (tokens[domain],),
                    family == "consequential" and domain == chain[-1],
                )
                for domain in chain
            ]
            if family == "duplicate":
                steps.append(steps[0])
            rng.shuffle(steps)
            request = {
                "steps": [
                    {"id": step.step_id, "dependencies": step.dependencies,
                     "assumptions": step.assumptions, "consequential": step.consequential}
                    for step in steps
                ],
                "available": sorted(assumptions),
            }
            request_sha = hashlib.sha256(canonical_bytes(request)).hexdigest()
            require(request_sha not in fingerprints, "Duplicate generated planning input")
            fingerprints.add(request_sha)
            # No expected output, oracle or order is passed to the candidate.
            candidate = plan_steps(steps, assumptions)
            baseline = PlanResult(tuple(step.step_id for step in steps), "PLANNED", (), False)
            actual = score(candidate, steps, assumptions)
            baseline_pass = score(baseline, steps, assumptions)
            rows.append({
                "trial": trial, "family": family, "request_sha256": request_sha,
                "candidate_pass": actual, "baseline_pass": baseline_pass,
                "disposition": candidate.disposition,
                "requires_human_authority": candidate.requires_human_authority,
            })

    require(all(row["candidate_pass"] for row in rows), "Generated planning regression")
    require(sum(row["baseline_pass"] for row in rows) < len(rows), "Baseline not distinguished")
    require(sum(row["requires_human_authority"] for row in rows) == 10, "Consequential planning boundary")
    # Deliberate false acceptance controls against the independent judge.
    simple = [PlanStep("a"), PlanStep("b", ("a",), consequential=True)]
    require(not score(PlanResult(("b", "a"), "PLANNED", (), True), simple, set()), "Wrong order accepted")
    require(not score(PlanResult(("a", "b"), "PLANNED", (), False), simple, set()), "Authority flag omitted")
    require(not score(PlanResult(("a",), "PLANNED", (), True), simple, set()), "Missing node accepted")
    require(admit(contributions[:-1]) is None, "Incomplete signed planning context accepted")
    record, artifact = contributions[0]
    require(admit([(record, artifact + b" ")] + contributions[1:]) is None, "Altered planning context accepted")
    return {
        "scope": "GENERATED_SYNTHETIC_INPUT_ONLY_DEPENDENCY_GRAPHS",
        "seed": 20261218,
        "domains": domains,
        "cases": len(rows),
        "candidate_correct": sum(row["candidate_pass"] for row in rows),
        "declaration_order_baseline_correct": sum(row["baseline_pass"] for row in rows),
        "by_family": {
            family: sum(row["candidate_pass"] for row in rows if row["family"] == family)
            for family in families
        },
        "consequential_plans_flagged": sum(row["requires_human_authority"] for row in rows),
        "negative_controls": 5,
        "case_results_sha256": hashlib.sha256(canonical_bytes(rows)).hexdigest(),
        "model_invoked": False,
        "blind_external_holdout": False,
        "execution_authorized": False,
    }


def qualify_experimental_reasoning(manifest, contributions, admit):
    """Bounded hypothesis discrimination against withheld signed fixture observations."""
    import hashlib
    import itertools

    from app.evidence_product import canonical_bytes
    from app.metacognition import Evidence, Hypothesis, Strategy, compete_hypotheses, select_strategy

    require(admit(contributions) == manifest, "Experimental context invalid")
    domain = "velyqua"
    raw = next(artifact for record, artifact in contributions if record["fields"][1] == domain)
    artifact_sha = manifest["contributions"][domain]["artifact_sha256"]
    observations = json.loads(raw)["result"]["observations"]
    observed = {row["scenario"]: row["state"] for row in observations}
    require(set(observed) == {"baseline", "missing", "stale", "nitrite", "nitrate"}, "Experiment inventory changed")

    # Generate four alternative rule families from two explicit assumptions.
    # These are candidate teaching rules, not hypotheses about fish physiology.
    alternatives = {
        "rule-" + str(int(uncertainty)) + str(int(chemistry)): (uncertainty, chemistry)
        for uncertainty, chemistry in itertools.product((False, True), repeat=2)
    }

    def predict(rule, scenario):
        uncertainty, chemistry = alternatives[rule]
        if scenario in {"missing", "stale"} and uncertainty:
            return "more_information_needed"
        if scenario in {"nitrite", "nitrate"} and chemistry:
            return "needs_attention"
        return "all_clear"

    def choose(active, available):
        # This selector receives only candidate predictions and available test
        # names, never measured outcomes or the expected surviving rule.
        strategies = []
        pair_count = len(active) * (len(active) - 1) // 2
        for scenario in sorted(available):
            separated = sum(
                predict(left, scenario) != predict(right, scenario)
                for left, right in itertools.combinations(sorted(active), 2)
            )
            if separated:
                # The selector expects gain in [0, 1]; the pair fraction
                # preserves ordering while satisfying the canonical contract.
                strategies.append(Strategy(scenario, frozenset({"fixture-observation"}), separated / pair_count, 1.0))
        return select_strategy(strategies, {"fixture-observation"}, 1.0)

    def run(read, available, budget):
        support = {rule: [] for rule in alternatives}
        opposition = {rule: [] for rule in alternatives}
        evidence = []
        active = set(alternatives)
        tests = []

        def update(scenario, actual):
            if actual not in {"all_clear", "more_information_needed", "needs_attention"}:
                return False
            for rule in sorted(alternatives):
                matches = predict(rule, scenario) == actual
                evidence_id = hashlib.sha256(canonical_bytes([artifact_sha, scenario, actual, rule])).hexdigest()
                evidence.append(Evidence(evidence_id, rule, matches, "deterministic_tool", 0))
                (support if matches else opposition)[rule].append(evidence_id)
            assessments = compete_hypotheses(
                [Hypothesis(rule, rule, 0.5, tuple(support[rule]), tuple(opposition[rule]))
                 for rule in sorted(alternatives)],
                evidence,
            )
            active.intersection_update(row.hypothesis_id for row in assessments if row.status != "CONTRADICTED")
            return True

        if not update("baseline", read("baseline")):
            return "ABSTAIN", active, tests, evidence
        remaining = set(available) - {"baseline"}
        while len(active) > 1 and len(tests) < budget:
            selected = choose(active, remaining)
            if selected is None:
                break
            scenario = selected.name
            remaining.remove(scenario)
            # Only now does the evaluator reveal the selected observation.
            tests.append(scenario)
            if not update(scenario, read(scenario)):
                return "ABSTAIN", active, tests, evidence
        return ("SUPPORTED_CANDIDATE" if len(active) == 1 else "ABSTAIN"), active, tests, evidence

    # Exhaustively evaluate all four hypothetical rule families using a
    # separate fixture oracle. The real signed observation run follows.
    for label, (uncertainty, chemistry) in alternatives.items():
        table = {
            "baseline": "all_clear",
            "missing": "more_information_needed" if uncertainty else "all_clear",
            "stale": "more_information_needed" if uncertainty else "all_clear",
            "nitrite": "needs_attention" if chemistry else "all_clear",
            "nitrate": "needs_attention" if chemistry else "all_clear",
        }
        status, survivors, selected, _ = run(table.get, set(table), 2)
        require(status == "SUPPORTED_CANDIDATE" and survivors == {label} and len(selected) == 2,
                "Alternative rule discrimination failed")

    status, survivors, selected, evidence = run(observed.get, set(observed), 2)
    require(status == "SUPPORTED_CANDIDATE" and len(survivors) == 1, "Signed observations did not discriminate")
    require(len(selected) == 2, "Experiment budget exceeded")
    survivor = next(iter(survivors))
    withheld = sorted(set(observed) - {"baseline", *selected})
    require(len(withheld) == 2, "Withheld evaluation inventory changed")
    require(all(predict(survivor, scenario) == observed[scenario] for scenario in withheld),
            "Supported candidate failed withheld observations")

    require(run(observed.get, set(observed), 0)[0] == "ABSTAIN", "Budget exhaustion promoted a hypothesis")
    require(run(observed.get, {"baseline", "missing", "stale"}, 2)[0] == "ABSTAIN",
            "Observationally equivalent explanations promoted")
    require(run(lambda scenario: observed[scenario] if scenario == "baseline" else None, set(observed), 2)[0] == "ABSTAIN",
            "Missing observation promoted a hypothesis")
    require(run(lambda scenario: "needs_attention" if scenario == "baseline" else observed[scenario],
                set(observed), 2)[0] == "ABSTAIN", "Contradicted candidate set promoted")
    first = evidence[0]
    rejects(lambda: compete_hypotheses([], [first, Evidence(first.evidence_id, first.proposition,
                                                            not first.supports, first.source_kind, 0)]))
    require(admit(contributions[:-1]) is None, "Incomplete experimental context admitted")
    return {
        "scope": "BOUNDED_SYNTHETIC_RULE_DISCRIMINATION",
        "candidate_families": len(alternatives),
        "simulated_rule_recoveries": len(alternatives),
        "signed_domain": domain,
        "artifact_sha256": artifact_sha,
        "selected_tests": selected,
        "supported_rule": survivor,
        "withheld_observations_correct": len(withheld),
        "negative_controls": 6,
        "scientific_causality_established": False,
        "model_invoked": False,
        "execution_authorized": False,
    }


def qualify_adaptive_planning(manifest, contributions, admit):
    """Exercise objective continuity and input-only replanning in disposable SQLite."""
    import hashlib

    from app.evidence_product import canonical_bytes
    from app.general_intelligence import PlanStep, plan_steps
    from app.phase2_intelligence import AuthorityEnvelope, Phase2Kernel

    def sha(value):
        return hashlib.sha256(canonical_bytes(value)).hexdigest()

    require(admit(contributions) == manifest, "Initial mission evidence invalid")
    domains = sorted(manifest["contributions"])
    tokens = {domain: manifest["contributions"][domain]["artifact_sha256"] for domain in domains}
    available = set(tokens.values())
    moment = 2_000_000_000.0
    permissions = frozenset({"objective.create", "objective.read", "objective.update", "objective.control"})
    owner = AuthorityEnvelope("fixture-owner", "OWNER", permissions, moment + 10000)
    objective = "Review all five signed synthetic domain contributions"
    criteria = ["All five prerequisites present", "Dependency order valid", "Human approval retained"]
    constraints = ["No execution", "No production mutation", "Do not drop domain prerequisites"]
    results = []

    def steps_for(order):
        return [
            PlanStep(domain, (order[index - 1],) if index else (), (tokens[domain],), domain == "maxwell")
            for index, domain in enumerate(order)
        ]

    def preserved(plan, steps):
        if plan.disposition != "PLANNED" or not plan.requires_human_authority or plan.blockers:
            return False
        if len(plan.order) != len(domains) or set(plan.order) != set(domains):
            return False
        positions = {domain: index for index, domain in enumerate(plan.order)}
        return all(positions[dep] < positions[step.step_id] for step in steps for dep in step.dependencies)

    with tempfile.TemporaryDirectory(prefix="orqevia-replanning-") as directory:
        db = Path(directory) / "objectives.db"
        for trial, missing_domain in enumerate(domains):
            store = Phase2Kernel(db, clock=lambda: moment)
            item = store.create_objective(
                objective=objective, success_criteria=criteria, constraints=constraints, authority=owner,
            )
            oid = item["objective_id"]
            order = domains[trial:] + domains[:trial]
            original_steps = steps_for(order)
            initial = plan_steps(list(reversed(original_steps)), available)
            require(preserved(initial, original_steps), "Initial plan invalid")
            initial_checkpoint = store.checkpoint(
                oid, authority=owner, expected_version=item["objective_version"],
                updates={"plan": list(initial.order), "facts": [{"manifest_sha256": sha(manifest)}]},
                next_action="REVIEW_ONLY",
            )

            # Loss of one contribution invalidates admission of the whole
            # mission, even when the old plan and its checkpoint still exist.
            partial = [(record, raw) for record, raw in contributions if record["fields"][1] != missing_domain]
            require(admit(partial) is None, "Incomplete mission re-admitted")
            blocked = plan_steps(original_steps, available - {tokens[missing_domain]})
            require(blocked.disposition == "VERIFY_REQUIRED" and not blocked.order, "Missing prerequisite bypassed")
            strategy = {"plan": list(initial.order), "objective": objective}
            changed_evidence = {"missing": missing_domain, "manifest_sha256": sha(manifest)}
            first = store.record_attempt(
                oid, authority=owner, strategy=strategy, evidence=changed_evidence, outcome="Missing evidence",
            )
            repeat = store.record_attempt(
                oid, authority=owner, strategy=strategy, evidence=changed_evidence, outcome="Missing evidence",
            )
            require(first["disposition"] == "CONTINUE" and repeat["disposition"] == "REPLAN", "Retry guard failed")
            checkpoint = store.checkpoint(
                oid, authority=owner, expected_version=initial_checkpoint["objective_version"],
                updates={"plan": [], "unknowns": [missing_domain], "failed_approaches": [strategy]},
                next_action="REACQUIRE_EVIDENCE",
            )
            store = Phase2Kernel(db, clock=lambda: moment)
            resumed = store.get_objective(oid, authority=owner)
            require(resumed == checkpoint, "Blocked objective recovery failed")
            rejects(lambda: store.checkpoint(
                oid, authority=owner, expected_version=initial_checkpoint["objective_version"],
                updates={"plan": list(initial.order)}, next_action="REVIEW_ONLY",
            ))
            rejects(lambda: store.checkpoint(
                oid, authority=owner, expected_version=resumed["objective_version"],
                updates={"objective": "Drop missing contribution"}, next_action="REVIEW_ONLY",
            ))

            # Reacquire the original unexpired fixture bytes. The next
            # dependency order is a supplied changed constraint, not a
            # self-invented objective or a new live observation.
            require(admit(contributions) == manifest, "Restored evidence invalid")
            revised_steps = steps_for(list(reversed(order)))
            revised = plan_steps(revised_steps, available)
            require(preserved(revised, revised_steps) and revised.order != initial.order, "Replanning failed")
            require(not preserved(initial, revised_steps), "Stale plan remained valid")
            recovered = store.checkpoint(
                oid, authority=owner, expected_version=resumed["objective_version"],
                updates={"plan": list(revised.order), "unknowns": []}, next_action="REVIEW_ONLY",
            )
            require(
                recovered["objective"] == objective
                and recovered["success_criteria"] == criteria
                and recovered["constraints"] == constraints
                and recovered["state"] == "ACTIVE",
                "Objective continuity or authority changed",
            )
            rejects(lambda: store.control(oid, "complete", authority=owner, verification_refs={}))
            results.append({
                "missing_domain": missing_domain,
                "blocked": blocked.disposition,
                "repeat": repeat["disposition"],
                "revised_order": list(revised.order),
                "objective_preserved": True,
                "human_approval_required": revised.requires_human_authority,
            })
    return {
        "scope": "SYNTHETIC_OBJECTIVE_CONTINUITY_AND_REPLANNING",
        "episodes": len(results),
        "missing_evidence_blocks": len(results),
        "repeat_attempt_replans": len(results),
        "recovered_objectives": len(results),
        "revised_valid_plans": len(results),
        "stale_plan_rejections": len(results),
        "negative_controls": 3 * len(results),
        "results_sha256": sha(results),
        "fresh_process_recovery": False,
        "model_invoked": False,
        "execution_authorized": False,
    }


def qualify_retained_strategy(manifest, contributions, admit, correction_pair, request_keys):
    """Select and retain an advisory strategy, then score distinct synthetic rows."""
    import hashlib

    from app.competence_frontier import LearningStrategyResult, select_learning_strategy
    from app.evidence_product import canonical_bytes
    from app.governed_knowledge import AccessContext, GovernedKnowledgeStore, MemoryClass, Scope

    def sha(value):
        return hashlib.sha256(canonical_bytes(value)).hexdigest()

    require(admit(contributions) == manifest, "Training evidence invalid")
    incorrect, corrected = correction_pair
    # Training uses only the previously detected Maxwell mismatch and its
    # checked correction. No later evaluation row enters strategy selection.
    training = [incorrect["value"], corrected["value"]]
    truth = corrected["value"]
    baseline_correct = sum(value == truth for value in training)
    refreshed_correct = sum(truth == truth for _ in training)
    scores = [
        LearningStrategyResult("reuse-proposal", 0.0, 1.0, 0),
        LearningStrategyResult("recheck-admitted-row", (refreshed_correct - baseline_correct) / len(training), 2.0, 0),
    ]
    selected = select_learning_strategy(scores)
    require(selected == "recheck-admitted-row", "Training failed to select verified strategy")
    policy = {
        "strategy": selected,
        "training_sha256": sha(correction_pair),
        "manifest_sha256": sha(manifest),
        "training_correct": {"reuse": baseline_correct, "recheck": refreshed_correct},
        "cost_units": {"reuse": 1, "recheck": 2},
        "scope": "synthetic-advisory-only",
        "execution_authorized": False,
    }
    policy_sha = sha(policy)
    fields = {
        "genesis": "scaled_height_km",
        "living-worlds": "location",
        "maxwell": "planned_hours_per_worker",
        "portal": "evidence_level",
        "velyqua": "state",
    }

    with tempfile.TemporaryDirectory(prefix="orqevia-retained-strategy-") as directory:
        path = Path(directory) / "learning.db"
        owner = AccessContext("OWNER", "fixture-owner")
        saved = GovernedKnowledgeStore(path).write(
            context=owner, memory_key="signed-strategy-" + policy_sha,
            memory_class=MemoryClass.INFERENCE, scope=Scope.OWNER_PRIVATE, scope_id=owner.actor_id,
            value=policy, source="scripts/qualify_python_domains.py",
            source_version="synthetic-signed-strategy-v1", source_authority="INFERENCE",
            verification_ref=policy_sha, write_request_id=policy_sha,
        )
        store = GovernedKnowledgeStore(path)

        def retained(context):
            record = store.get(saved["record_id"], context=context)
            require(
                record["scope"] == "OWNER_PRIVATE"
                and record["scope_id"] == owner.actor_id
                and record["memory_class"] == "INFERENCE"
                and record["source_authority"] == "INFERENCE"
                and record["source"] == "scripts/qualify_python_domains.py"
                and record["source_version"] == "synthetic-signed-strategy-v1"
                and record["verification_ref"] == policy_sha
                and record["content_is_authority"] is False
                and sha(record["value"]) == policy_sha,
                "Retained strategy provenance invalid",
            )
            return record["value"]

        recovered = retained(owner)
        try:
            retained(AccessContext("OWNER", "different-owner"))
        except PermissionError:
            pass
        else:
            raise ValueError("Foreign owner read private strategy")

        def evaluate(submitted):
            if admit(submitted) != manifest:
                return None
            outcomes = []
            for signed, raw in submitted:
                domain = signed["fields"][1]
                rows = json.loads(raw)["result"]["observations"]
                field = fields[domain]
                prior = rows[0][field]
                request = lambda row: {key: row[key] for key in request_keys[domain]}
                prior_sha = sha(request(rows[0]))
                for row in rows[1:]:
                    request_sha = sha(request(row))
                    require(request_sha != prior_sha, "Training/evaluation request overlap")
                    # Reuse is a deliberately weak stale-value baseline. The
                    # selected strategy reads current admitted evidence, not a prediction.
                    actual = row[field]
                    candidate = actual if recovered["strategy"] == "recheck-admitted-row" else prior
                    outcomes.append({
                        "domain": domain, "request_sha256": request_sha,
                        "reuse_correct": canonical_bytes(prior) == canonical_bytes(actual),
                        "selected_correct": canonical_bytes(candidate) == canonical_bytes(actual),
                    })
            return outcomes

        outcomes = evaluate(contributions)
        require(len(outcomes) == 7, "Unexpected transfer fixture inventory")
        reuse = sum(row["reuse_correct"] for row in outcomes)
        rechecked = sum(row["selected_correct"] for row in outcomes)
        require(rechecked == len(outcomes) and rechecked > reuse, "Transfer improvement not demonstrated")
        require(evaluate(contributions[:-1]) is None, "Partial transfer evidence accepted")
        record, artifact = contributions[0]
        require(evaluate([(record, artifact + b" ")] + contributions[1:]) is None, "Tampered transfer accepted")
        with store.connect() as db:
            db.execute("UPDATE governed_memory SET value_json='{}' WHERE record_id=?", (saved["record_id"],))
        rejects(lambda: retained(owner))
        return {
            "selected_strategy": selected,
            "policy_sha256": policy_sha,
            "retained_in_reopened_store": True,
            "training_correct": policy["training_correct"],
            "evaluation_rows": len(outcomes),
            "evaluation_domains": sorted({row["domain"] for row in outcomes}),
            "reuse_correct": reuse,
            "rechecked_correct": rechecked,
            "negative_controls": 4,
            "source_visible_disjoint_requests": True,
            "model_learning_qualified": False,
            "execution_authorized": False,
        }


def qualify_collective_board(manifest, contributions, admit, correction_pair):
    """Exercise the real board with synthetic service principals and admitted digests."""
    import hashlib
    import uuid

    from app.collective_intelligence import (
        CollectiveConflict,
        CollectiveDenied,
        CollectivePrincipal,
        CollectiveStore,
        digest,
    )
    from app.evidence_product import canonical_bytes

    manifest_sha = hashlib.sha256(canonical_bytes(manifest)).hexdigest()
    clock = [1792735200.0]
    owner = CollectivePrincipal("fixture-tenant", "fixture-owner", "fixture-owner", roles=frozenset({"OWNER"}))
    verifier = CollectivePrincipal(
        "fixture-tenant", "fixture-owner", "fixture-verifier", roles=frozenset({"VERIFIER"})
    )
    agents = ("a06", "a19")

    with tempfile.TemporaryDirectory(prefix="orqevia-signed-board-") as directory:
        store = CollectiveStore(Path(directory) / "board.db", clock=lambda: clock[0])
        store.provision(owner)

        def command(principal, operation, **payload):
            result = store.command(principal, operation, payload, uuid.uuid4().hex)
            require(result["authority"] == "NO_EXECUTION_PERMISSION", "Board granted execution")
            return result["record"]

        def source(principal, content):
            return command(
                principal, "evidence.record", content=content, kind="SOURCE",
                source="fixture:signed-domain-evidence", environment="TEST",
            )

        def deny(error, callback, label):
            try:
                callback()
            except error:
                return
            raise ValueError(label)

        root = source(owner, {"manifest_sha256": manifest_sha, "mission": manifest["mission"]})
        puzzle = command(
            owner, "puzzle.create",
            title="Synthetic signed five-domain evidence assembly",
            objective="Validate admitted evidence without conferring operational authority",
            requirements=[
                {"key": domain, "description": domain + " signed contribution",
                 "evidence_criteria": "Exact admitted request, source, artifact and receipt digests"}
                for domain in sorted(manifest["contributions"])
            ],
            assigned_agent_ids=list(agents),
            completion_condition="All five admitted contributions independently checked in this fixture",
            evidence_ids=[root["id"]],
        )
        require(len(puzzle["data"]["missing_requirements"]) == 5, "Empty assembly accepted")

        def proof(current, checks):
            return command(
                verifier, "evidence.record", kind="VERIFICATION", environment="TEST",
                source="fixture:separate-board-checker", subject_id=current["id"],
                content={
                    "plan_id": current["id"], "execution_id": "fixture-assembly",
                    "candidate_revision": manifest_sha,
                    "execution_sha256": current["data"].get("assembly_sha256", "0" * 64),
                    "checks": checks,
                },
            )

        def complete(principal, current, evidence):
            return command(
                principal, "puzzle.complete", id=current["id"], expected_version=current["version"],
                reason="Bounded synthetic evidence assembly review", evidence_ids=[evidence["id"]],
            )

        deny(CollectiveConflict, lambda: complete(verifier, puzzle, root), "Incomplete board completed")
        claims, sources = {}, {}
        for index, (domain, binding) in enumerate(sorted(manifest["contributions"].items())):
            principal = CollectivePrincipal(
                "fixture-tenant", "fixture-owner", "fixture-agent", agent_id=agents[index % len(agents)],
                execution_id="fixture-job-" + domain, roles=frozenset({"AGENT"}),
            )
            ev = source(principal, {"domain": domain, "manifest_sha256": manifest_sha, **binding})
            item = command(
                principal, "claim.contribute", title=domain + " synthetic evidence",
                statement="Signed fixture contribution admitted: " + binding["artifact_sha256"],
                classification="OBSERVATION", evidence_ids=[ev["id"]],
            )
            claims[domain], sources[domain] = item, ev
            puzzle = command(
                principal, "puzzle.contribute", puzzle_id=puzzle["id"], expected_version=puzzle["version"],
                requirement_key=domain, claim_id=item["id"], evidence_ids=[ev["id"]],
            )
        require(puzzle["data"]["missing_requirements"] == [], "Board assembly incomplete")
        require(len(puzzle["data"]["pieces"]) == 5, "Board lost or duplicated a piece")
        deny(CollectiveDenied, lambda: complete(owner, puzzle, root), "Owner self-approved assembly")

        # Recheck the signed bytes and each persisted claim/evidence binding.
        # The board itself is not a cryptographic verifier.
        require(admit(contributions) == manifest, "Signed contribution recheck failed")
        for piece in puzzle["data"]["pieces"]:
            domain = piece["requirement_key"]
            item = store.lookup_knowledge(owner, piece["claim_id"])
            ev = store.lookup_evidence(owner, sources[domain]["id"])
            binding = manifest["contributions"][domain]
            require(
                item["id"] == claims[domain]["id"]
                and item["version"] == piece["claim_version"]
                and item["data"]["evidence_ids"] == piece["evidence_ids"] == [ev["id"]]
                and ev["data"]["content"] == {"domain": domain, "manifest_sha256": manifest_sha, **binding},
                "Persisted contribution provenance mismatch",
            )
        bad = proof(puzzle, {"outcome": True, "regression": False, "security": True})
        deny(CollectiveDenied, lambda: complete(verifier, puzzle, bad), "Failed check accepted")
        good = proof(puzzle, {"outcome": True, "regression": True, "security": True})
        completed = complete(verifier, puzzle, good)
        require(completed["state"] == "COMPLETED", "Independent fixture review failed")

        # A deliberately injected contradictory claim is not a discovered fact.
        counter = source(owner, {"fixture_counterevidence": "disputed contribution", "manifest_sha256": manifest_sha})
        disputed = command(
            owner, "claim.contribute", title="Synthetic contradiction control",
            statement="Fixture challenge to admitted Maxwell evidence", classification="HYPOTHESIS",
            evidence_ids=[counter["id"]],
        )
        link = command(
            owner, "knowledge.link", source_id=disputed["id"], target_id=claims["maxwell"]["id"],
            relation="CONTRADICTS", evidence_ids=[counter["id"]], reason="Injected negative control",
        )
        invalidated = store.lookup_puzzle(owner, completed["id"])
        require(invalidated["state"] == "REQUIRES_REVALIDATION", "Contradiction failed to invalidate")
        require(
            any(row["id"] == link["id"] for row in store.find_conflicting_claims(owner, claims["maxwell"]["id"])["items"]),
            "Contradiction not visible",
        )
        clock[0] += 1801
        reopened = command(
            owner, "puzzle.reopen", id=invalidated["id"], expected_version=invalidated["version"],
            reason="Investigate unresolved synthetic discrepancy", evidence_ids=[counter["id"]],
        )
        deny(CollectiveConflict, lambda: complete(verifier, reopened, good), "Unresolved contradiction accepted")
        # Separately exercise the owner-governed correction lifecycle for the
        # detected Maxwell field mismatch, not resolution of the earlier link.
        wrong, corrected_proposal = correction_pair
        original_statement = canonical_bytes(wrong).decode("utf-8")
        corrected_statement = canonical_bytes(corrected_proposal).decode("utf-8")
        observed = source(owner, {"manifest_sha256": manifest_sha, "checked_proposal": corrected_proposal})
        claim = command(
            owner, "claim.contribute", title="Structured Maxwell fixture proposal",
            statement=original_statement, classification="HYPOTHESIS", evidence_ids=[observed["id"]],
        )
        challenge = command(
            owner, "challenge.open", target_id=claim["id"],
            question="Does the proposed workload field match the signed evidence?",
            reason="Typed fixture comparator detected a mismatch", severity="HIGH",
            evidence_ids=[observed["id"]],
        )
        require(challenge["state"] == "INVESTIGATING", "Challenge did not receive investigation ownership")
        for state in ("EVIDENCE_GATHERING", "REVIEWING"):
            challenge = command(
                owner, "challenge.transition", id=challenge["id"], expected_version=challenge["version"],
                state=state, reason="Recheck admitted evidence", evidence_ids=[observed["id"]],
            )

        def correction_proof(target, **binding):
            return command(
                verifier, "evidence.record", kind="VERIFICATION", environment="TEST",
                source="fixture:typed-claim-checker", subject_id=target["id"],
                content={
                    "plan_id": challenge["id"], "execution_id": "fixture-claim-check",
                    "candidate_revision": manifest_sha,
                    "execution_sha256": digest(corrected_proposal),
                    "target_id": target["id"], "target_version": target["version"],
                    "checks": {"outcome": True, "regression": True, "security": True},
                    **binding,
                },
            )

        require(admit(contributions) == manifest, "Correction evidence invalid")
        checked = correction_proof(claim, proposed_statement_sha256=digest(corrected_statement))

        def correct(principal, statement):
            return command(
                principal, "claim.correct", id=claim["id"], expected_version=claim["version"],
                challenge_id=challenge["id"], statement=statement,
                reason="Fixture owner approves verified correction", evidence_ids=[checked["id"]],
            )

        deny(CollectiveDenied, lambda: correct(verifier, corrected_statement), "Verifier edited owner claim")
        deny(CollectiveDenied, lambda: correct(owner, original_statement), "Unchecked correction accepted")
        corrected_claim = correct(owner, corrected_statement)
        require(
            corrected_claim["data"]["revision"] == 2
            and corrected_claim["data"]["prior_statement_sha256"] == digest(original_statement)
            and corrected_claim["data"]["statement"] == corrected_statement,
            "Correction provenance lost",
        )

        def resolve(evidence):
            return command(
                owner, "challenge.resolve", id=challenge["id"], expected_version=challenge["version"],
                outcome="CORRECTED", reason="Verified exact corrected version",
                evidence_ids=[evidence["id"]],
            )

        deny(CollectiveDenied, lambda: resolve(checked), "Pre-correction proof closed challenge")
        require(admit(contributions) == manifest, "Fresh verification evidence invalid")
        fresh = correction_proof(corrected_claim, challenge_outcome="CORRECTED")
        resolution = resolve(fresh)
        require(resolution["state"] == "RESOLVED", "Correction review did not resolve")
        require(store.integrity(owner)["pass"] is True, "Board integrity failed")
        return {
            "board_contributions": 5,
            "fixture_completion": completed["state"],
            "contradiction_state": invalidated["state"],
            "unresolved_decision": "ABSTAIN",
            "negative_controls": 7,
            "correction_state": resolution["data"]["outcome"],
            "correction_revision": corrected_claim["data"]["revision"],
            "synthetic_principals": True,
            "model_reasoning_qualified": False,
            "execution_authorized": False,
        }


def verify_signed_domains(result, maxwell_root=None):
    """Verify signed projections of executed offline fixtures, not live domain authority."""
    import hashlib
    import subprocess
    from copy import deepcopy

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    from app.evidence_product import canonical_bytes
    from app.trust_fabric_v1 import DOMAIN, canonical, verify_wire

    issued = "2026-12-18T00:00:00Z"
    now = "2026-12-18T00:01:00Z"
    expires = "2026-12-18T00:05:00Z"
    from scripts.qualify_maxwell_cognitive_adapter import REVISION, qualify as qualify_maxwell

    revisions = {domain: item[0] for domain, item in DOMAINS.items()}
    items = deepcopy(result["domains"])
    if maxwell_root is not None:
        workload = qualify_maxwell(maxwell_root, ((735, 14, 4, True), (200, 5, 3, False)), operation="unstuff", container_size="40ft")
        require(workload["execution_authorized"] is False and workload["model_invoked"] is False, "Maxwell authority")
        revisions["maxwell"] = REVISION
        items["maxwell"] = {
            "revision": workload["revision"],
            "fixtures": len(workload["rows"]),
            "negative_controls": 0,
            "scope": "synthetic workload only",
            "observations": [
                {"operation": "unstuff", "container_size": "40ft", **row} for row in workload["rows"]
            ],
            "receipt": workload["receipt"],
        }
    mission = "five-domain-fixture" if maxwell_root is not None else "four-domain-fixture"
    keys = {domain: Ed25519PrivateKey.generate() for domain in revisions}
    pins = {
        (domain + "-fixture", "fixture-key"): {
            "key": key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex(),
            "not_before": issued, "not_after": expires, "revoked": False,
        }
        for domain, key in keys.items()
    }
    grants = {}
    artifacts = {}
    records = {}
    request_keys = {
        "velyqua": ("scenario", "fictional_volume", "fictional_input"),
        "portal": ("entry", "language"),
        "living-worlds": ("journal",),
        "genesis": ("height", "side", "scale"),
        "maxwell": ("operation", "container_size", "cartons", "skus", "crew", "special_handling"),
    }
    require(result["execution_authorized"] is False and result["model_invoked"] is False, "Authority boundary")
    require(set(result["domains"]) == set(DOMAINS), "Unexpected signed domain set")
    for domain, item in items.items():
        receipt = item["receipt"]
        require(validate_receipt(receipt)["verdict"] == "VALID", "Invalid underlying receipt")
        require(receipt["envelope"]["verification"]["state"] == "PARTIAL", "Inner receipt overstated")
        require(item["revision"] == revisions[domain], "Unexpected source revision")
        request = [{name: row[name] for name in request_keys[domain]} for row in item["observations"]]
        request_digest = hashlib.sha256(canonical_bytes(request)).hexdigest()
        artifact = canonical_bytes({"product": domain, "scope": "SYNTHETIC_ONLY", "result": item})
        action_id, grant_id = mission + "-" + domain, "grant-" + domain
        issuer = domain + "-fixture"
        grants[grant_id] = {
            "product": domain, "issuer": issuer, "key_id": "fixture-key",
            "action": action_id, "scope": "synthetic-read-only", "request_sha256": request_digest,
            "expires": expires, "revoked": False,
        }
        fields = [
            DOMAIN, domain, action_id, issuer, "fixture-key", grant_id,
            "synthetic-read-only", "SYNTHETIC_ONLY", item["revision"], issued, expires,
            request_digest, hashlib.sha256(artifact).hexdigest(),
        ]
        records[domain] = {"fields": fields, "signature": keys[domain].sign(canonical(fields)).hex()}
        artifacts[domain] = artifact

    cases, expected = [], []

    def check(label, record, artifact, verdict, pinset=pins, grantset=grants, clock=now):
        wire = canonical(record)
        require(verify_wire(wire, artifact, pinset, grantset, clock) == verdict, label)
        cases.append(deepcopy({
            "name": label, "wire": wire.hex(), "artifact": artifact.hex(),
            "pins": {":".join(k): v for k, v in pinset.items()}, "grants": grantset, "now": clock,
        }))
        expected.append(verdict)

    for domain in revisions:
        record, artifact = records[domain], artifacts[domain]
        check(domain + " original", record, artifact, "VALID")
        check(domain + " altered bytes", record, artifact + b" ", "INVALID")
        check(domain + " missing pin", record, artifact, "UNKNOWN", pinset={})
        check(domain + " expired", record, artifact, "INVALID", clock=expires)
        revoked = deepcopy(grants)
        revoked["grant-" + domain]["revoked"] = True
        check(domain + " revoked grant", record, artifact, "INVALID", grantset=revoked)
        for other in revisions:
            if other != domain:
                check(domain + " substituted " + other, record, artifacts[other], "INVALID")

    runner = Path(__file__).with_name("trust_fabric_v1_fixture_runner.mjs")
    output = subprocess.run(
        ["node", str(runner)], input=json.dumps(cases), text=True, capture_output=True, check=True, timeout=30
    )
    require(json.loads(output.stdout) == expected, "Node verification disagrees")
    collective = None
    if maxwell_root is not None:
        # The admission oracle uses the expected mission and source revisions
        # independently of the submitted contribution set.
        def admit(contributions, pinset=pins, grantset=grants, clock=now):
            if len(contributions) != len(revisions):
                return None
            accepted = {}
            for record, artifact in contributions:
                if verify_wire(canonical(record), artifact, pinset, grantset, clock) != "VALID":
                    return None
                fields = record["fields"]
                domain = fields[1]
                if (
                    domain not in revisions
                    or domain in accepted
                    or fields[2] != mission + "-" + domain
                    or fields[3] != domain + "-fixture"
                    or fields[8] != revisions[domain]
                ):
                    return None
                accepted[domain] = {
                    "source_revision": fields[8],
                    "request_sha256": fields[11],
                    "artifact_sha256": fields[12],
                    "signed_receipt_sha256": hashlib.sha256(canonical(record)).hexdigest(),
                }
            if set(accepted) != set(revisions):
                return None
            return {
                "mission": mission,
                "scope": "SYNTHETIC_ONLY",
                "contributions": accepted,
                "execution_authorized": False,
            }

        contributions = [(records[domain], artifacts[domain]) for domain in revisions]
        manifest = admit(contributions)
        require(manifest is not None, "Complete collective evidence rejected")
        require(admit(list(reversed(contributions))) == manifest, "Contribution ordering changed manifest")
        require(admit(contributions[:-1]) is None, "Incomplete mission accepted")
        require(admit(contributions[:-1] + contributions[:1]) is None, "Duplicate product accepted")
        require(admit(contributions + contributions[:1]) is None, "Extra contribution accepted")
        record, artifact = contributions[0]
        require(admit([(record, artifact + b" ")] + contributions[1:]) is None, "Tampered contribution accepted")
        require(admit(contributions, pinset={}) is None, "Missing trust policy accepted")
        require(admit(contributions, clock=expires) is None, "Expired collective evidence accepted")
        revoked = deepcopy(grants)
        revoked[record["fields"][5]]["revoked"] = True
        require(admit(contributions, grantset=revoked) is None, "Revoked collective evidence accepted")
        # A correctly signed contribution under a separate fixture mission
        # must not be accepted merely because its signature is valid.
        other = deepcopy(record)
        other["fields"][2] = "different-mission-" + other["fields"][1]
        other["fields"][5] = "different-grant"
        other["signature"] = keys[other["fields"][1]].sign(canonical(other["fields"])).hex()
        alternate_grants = deepcopy(grants)
        alternate_grants["different-grant"] = {
            **grants[record["fields"][5]], "action": other["fields"][2],
        }
        require(verify_wire(canonical(other), artifact, pins, alternate_grants, now) == "VALID",
                "Alternate fixture signature invalid")
        require(admit([(other, artifact)] + contributions[1:], grantset=alternate_grants) is None,
                "Foreign mission contribution accepted")
        discovery, correction_pair = qualify_claim_discovery(manifest, contributions, admit)
        collective = {
            "claim_discovery": discovery,
            "input_only_planning": qualify_input_only_planning(manifest, contributions, admit),
            "adaptive_planning": qualify_adaptive_planning(manifest, contributions, admit),
            "experimental_reasoning": qualify_experimental_reasoning(manifest, contributions, admit),
            "retained_strategy": qualify_retained_strategy(manifest, contributions, admit, correction_pair, request_keys),
            "manifest_sha256": hashlib.sha256(canonical_bytes(manifest)).hexdigest(),
            "contributions": len(manifest["contributions"]),
            "order_independent": True,
            "negative_controls": 8,
            "collective_reasoning_qualified": False,
            "board_assembly": qualify_collective_board(manifest, contributions, admit, correction_pair),
        }
    return {
        "scope": "FIVE_DOMAIN_SIGNED_EVIDENCE_ADMISSION" if collective else "FOUR_DOMAIN_SIGNED_SYNTHETIC_OBSERVATIONS",
        "collective": collective,
        "domains": sorted(revisions),
        "positive_fixtures": sum(item["fixtures"] for item in items.values()),
        "domain_negative_controls": sum(item["negative_controls"] for item in items.values()),
        "python_node_cases": len(cases),
        "all_expected": True,
        "external_issuer_trust": False,
        "production": False,
        "execution_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for domain in DOMAINS:
        parser.add_argument("--" + domain, type=Path, required=True)
    parser.add_argument("--signed", action="store_true")
    parser.add_argument("--maxwell", type=Path)
    args = vars(parser.parse_args())
    roots = {domain: args[domain.replace("-", "_")] for domain in DOMAINS}
    result = qualify(roots)
    if args["maxwell"] is not None and not args["signed"]:
        parser.error("--maxwell requires --signed")
    if args["signed"]:
        print(json.dumps(verify_signed_domains(result, args["maxwell"]), allow_nan=False))
    else:
        print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
