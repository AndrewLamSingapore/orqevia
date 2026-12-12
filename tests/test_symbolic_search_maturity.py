"""Finite-domain solver comparison against a separate exhaustive oracle.

Synthetic structural tests; neither neural inference nor deployment is measured.
"""

from itertools import product

from app.hyper_inference.engines import run_engine


def oracle(variables, domains, constraints):
    """Independent complete-assignment enumerator for small finite fixtures."""
    for values in product(*(domains[v] for v in variables)):
        assignment = dict(zip(variables, values))
        valid = True
        for constraint in constraints:
            vals = [assignment[v] for v in constraint["vars"]]
            op = constraint["type"]
            if op == "eq":
                valid &= all(a == b for a, b in zip(vals, vals[1:]))
            elif op == "neq":
                valid &= all(a != b for i, a in enumerate(vals) for b in vals[i + 1 :])
            elif op == "lt":
                valid &= vals[0] < vals[1]
            else:
                raise AssertionError("unknown fixture operator")
        if valid:
            yield assignment


def test_solver_agrees_with_exhaustive_oracle():
    variables = ["a", "b", "c"]
    domain_options = [[], [0], [1], [0, 1], [1, 2]]
    operations = [
        {"type": "eq", "vars": variables},
        {"type": "neq", "vars": variables},
        {"type": "lt", "vars": ["a", "b"]},
        {"type": "lt", "vars": ["b", "c"]},
    ]
    for choices in product(domain_options, repeat=3):
        domains = dict(zip(variables, choices))
        for mask in range(1 << len(operations)):
            constraints = [op for i, op in enumerate(operations) if mask & (1 << i)]
            expected = list(oracle(variables, domains, constraints))
            actual = run_engine(
                "reasoning.constraint",
                {
                    "variables": variables,
                    "domains": domains,
                    "constraints": constraints,
                },
            )
            assert actual.ok
            assert actual.conclusion["satisfiable"] is bool(expected)
            assert actual.grants_authority is False
            if expected:
                assert actual.conclusion["assignment"] in expected
            else:
                assert actual.conclusion["assignment"] is None


def test_partial_all_different_detects_unsat_within_ten_nodes():
    variables = [f"x{i}" for i in range(12)]
    domains = {v: [0, 1] for v in variables}
    constraints = [{"type": "neq", "vars": variables}]
    assert not list(oracle(variables, domains, constraints))
    actual = run_engine(
        "reasoning.constraint",
        {
            "variables": variables,
            "domains": domains,
            "constraints": constraints,
            "max_nodes": 10,
        },
    )
    assert actual.ok
    assert actual.conclusion["satisfiable"] is False
    assert "visited=10" in actual.trace


def test_budget_exhaustion_remains_unknown_not_unsat():
    actual = run_engine(
        "reasoning.constraint",
        {
            "variables": ["a", "b", "c"],
            "domains": {"a": [0, 1], "b": [0, 1], "c": [0, 1]},
            "constraints": [{"type": "neq", "vars": ["a", "b", "c"]}],
            "max_nodes": 9,
        },
    )
    assert not actual.ok
    assert actual.conclusion["satisfiable"] is None
    assert "search_budget_exhausted" in actual.uncertainties
    assert not actual.grants_authority
