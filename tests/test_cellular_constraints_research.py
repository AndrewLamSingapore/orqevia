"""Adversarial and oracle checks of the offline cellular experiment."""
from copy import deepcopy

import pytest

from research.cellular_constraints import fixtures, oracle, propagate, solve_variant, valid_witness


@pytest.mark.parametrize("method", ["cellular_rounds", "worklist"])
def test_all_witnesses_preserved_and_no_input_mutation(method):
    for _, _, source in fixtures():
        before = deepcopy(source)
        reduced, metrics = propagate(source, method)
        assert source == before
        assert metrics["converged"]
        assert oracle(reduced) == oracle(source)


def test_odd_cycle_requires_exact_solver():
    problem = {"variables": ["a", "b", "c"], "domains": {key: [0, 1] for key in "abc"},
               "constraints": [{"type": "neq", "vars": list(edge)} for edge in ("ab", "bc", "ca")]}
    assert propagate(problem, "cellular_rounds")[0] == problem
    answer, _ = solve_variant(problem, "cellular_rounds", 100)
    assert answer["status"] == "UNSAT"
    assert not answer["grants_authority"]


@pytest.mark.parametrize("method", ["cellular_rounds", "worklist"])
def test_small_edge_budget_preserves_witness_and_abstention(method):
    problem = {"variables": ["a", "b", "c"], "domains": {"a": [0, 1], "b": [0, 1], "c": [1]},
               "constraints": [{"type": "eq", "vars": ["a", "b", "c"]}]}
    reduced, metrics = propagate(problem, method, arc_budget=1)
    assert metrics["arc_visits"] <= 1
    assert not metrics["converged"]
    assert oracle(reduced) == oracle(problem)
    answer, _ = solve_variant(problem, method, 1, arc_budget=1)
    assert answer["status"] == "UNKNOWN"


@pytest.mark.parametrize("bad", [True, 0, -1, 50001, 1.1])
def test_invalid_arc_budget_rejected(bad):
    problem = next(fixtures())[2]
    with pytest.raises(ValueError):
        propagate(problem, "cellular_rounds", arc_budget=bad)


@pytest.mark.parametrize("method", ["cellular_rounds", "worklist"])
def test_source_validation_and_original_witness(method):
    problem = {"variables": ["x", "y"], "domains": {"x": [False], "y": [1]},
               "constraints": [{"type": "lt", "vars": ["x", "y"]}]}
    with pytest.raises(ValueError):
        propagate(problem, method)
    assert not valid_witness(problem, {"x": False, "y": 1})


def test_full_budget_and_fixed_point_agreement():
    for _, _, source in fixtures():
        a, _ = propagate(source, "cellular_rounds")
        b, _ = propagate(source, "worklist")
        assert a == b
        expected = "SAT" if oracle(source) else "UNSAT"
        for method in ("existing", "cellular_rounds", "worklist"):
            answer, _ = solve_variant(source, method, 10000)
            assert answer["status"] == expected
            assert not answer["production_verified"]
