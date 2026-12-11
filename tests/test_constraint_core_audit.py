"""Independent bounded audit checks; no gateway or host access."""
import itertools
import random

import pytest

from scripts.constraint_core_audit import audit_core


def problem(constraints, budget=10000):
    return {"variables": ["x", "y", "z"],
            "domains": {v: [0, 1] for v in ("x", "y", "z")},
            "constraints": [{"type": op, "vars": list(refs)} for op, refs in constraints],
            "max_nodes": budget}


def oracle(p, indices):
    for vals in itertools.product(*(p["domains"][v] for v in p["variables"])):
        a = dict(zip(p["variables"], vals))
        ok = True
        for i in indices:
            c = p["constraints"][i]
            x, y = (a[v] for v in c["vars"])
            ok &= (x == y if c["type"] == "eq" else x != y if c["type"] == "neq" else x < y)
        if ok:
            return a
    return None


def test_redundant_constraint_removed():
    p = problem([("eq", ("x", "y")), ("neq", ("x", "y")), ("eq", ("y", "z"))])
    row = audit_core(p)
    assert row["status"] == "UNSAT"
    assert row["core_indices"] == [0, 1]
    assert row["deletion_minimal"]
    assert not row["grants_authority"]


def test_exhaustion_is_unknown_and_partial_core_not_minimal():
    p = problem([("eq", ("x", "y")), ("neq", ("x", "y"))])
    assert audit_core(p, max_evaluations=7)["status"] == "UNKNOWN"
    row = audit_core(p, max_evaluations=8)
    assert row["status"] == "UNSAT"
    assert row["core_indices"] == [0, 1]
    assert not row["deletion_minimal"]
    assert row["evaluations"] == 8
    assert audit_core({**p, "max_nodes": 1})["status"] == "UNKNOWN"


def test_sat_witness_and_empty_constraints():
    p = problem([])
    row = audit_core(p)
    assert row["status"] == "SAT"
    assert row["assignment"] == {"x": 0, "y": 0, "z": 0}
    assert row["core_indices"] is None


def test_fixed_seed_independent_oracle():
    rng = random.Random(20261211)
    pairs = list(itertools.permutations(("x", "y", "z"), 2))
    for _ in range(120):
        p = problem([(rng.choice(("eq", "neq", "lt")), rng.choice(pairs))
                     for _ in range(rng.randrange(1, 9))])
        row = audit_core(p)
        expected = oracle(p, range(len(p["constraints"])))
        assert row["status"] == ("SAT" if expected is not None else "UNSAT")
        assert row["evaluations"] <= row["evaluation_budget"]
        if expected is None:
            core = row["core_indices"]
            assert oracle(p, core) is None
            assert row["deletion_minimal"]
            assert all(oracle(p, [j for j in core if j != i]) is not None for i in core)
        else:
            assert row["assignment"] == expected


@pytest.mark.parametrize("budget", [0, True, 10001, 1.5])
def test_invalid_budget(budget):
    with pytest.raises(ValueError):
        audit_core(problem([]), max_evaluations=budget)
