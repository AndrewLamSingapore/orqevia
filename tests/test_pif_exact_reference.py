"""Bounded offline qualification against exact binary-input rational arithmetic."""

from fractions import Fraction
from itertools import permutations
import random

import pytest

from app.pif.core import _solve, estimate_markov, hidden_filter


def determinant(matrix):
    size = len(matrix)
    result = Fraction(0)
    for order in permutations(range(size)):
        inversions = sum(order[i] > order[j] for i in range(size) for j in range(i + 1, size))
        term = Fraction((-1) ** inversions)
        for i, j in enumerate(order):
            term *= matrix[i][j]
        result += term
    return result


def exact_solution(matrix, rhs):
    rows = [[Fraction(value) for value in row] for row in matrix]
    targets = [Fraction(value) for value in rhs]
    denominator = determinant(rows)
    assert denominator
    return [
        determinant([[targets[i] if j == col else value for j, value in enumerate(row)] for i, row in enumerate(rows)])
        / denominator
        for col in range(len(rows))
    ]


def reference_systems():
    rng = random.Random(20261230)
    for size in range(1, 5):
        for case in range(12):
            matrix = [[rng.randint(-3, 3) for _ in range(size)] for _ in range(size)]
            for i, row in enumerate(matrix):
                row[i] = 1 + sum(abs(value) for j, value in enumerate(row) if j != i)
            rhs = [rng.randint(-8, 8) for _ in range(size)]
            yield pytest.param(matrix, rhs, id=f"size-{size}-case-{case}")


@pytest.mark.parametrize("scale", [1e-200, 1.0, 1e200])
@pytest.mark.parametrize("matrix,rhs", list(reference_systems()))
def test_exact_reference(scale, matrix, rhs):
    matrix = [[float(value * scale) for value in row] for row in matrix]
    rhs = [float(value * scale) for value in rhs]
    expected = exact_solution(matrix, rhs)
    actual = _solve(matrix, rhs)
    error = max(abs(Fraction(value) - reference) for value, reference in zip(actual, expected))
    norm = max(abs(value) for value in expected)
    bound = forward_error_bound(matrix, rhs, actual)
    assert error <= bound <= Fraction(1, 10**12) * max(Fraction(1), norm)


def forward_error_bound(matrix, rhs, actual):
    size = len(matrix)
    a = [[Fraction(value) for value in row] for row in matrix]
    b = [Fraction(value) for value in rhs]
    for i, row in enumerate(a):
        scale = max(abs(value) for value in row)
        a[i] = [value / scale for value in row]
        b[i] /= scale
    scaled = [[float(value) for value in row] for row in a]
    columns = [_solve(scaled, [float(i == j) for i in range(size)]) for j in range(size)]
    r = [[Fraction(value) for value in row] for row in zip(*columns)]
    x = [Fraction(value) for value in actual]
    delta = max(
        sum(abs(Fraction(i == j) - sum(r[i][k] * a[k][j] for k in range(size))) for j in range(size))
        for i in range(size)
    )
    assert delta < 1
    inverse_bound = max(sum(abs(value) for value in row) for row in r) / (1 - delta)
    residual = max(abs(target - sum(v * w for v, w in zip(row, x))) for row, target in zip(a, b))
    return inverse_bound * residual


def test_exact_forward_error_certificate():
    matrix = [[3.0, 1.0], [1.0, 2.0]]
    rhs = [1.0, 0.0]
    actual = _solve(matrix, rhs)
    bound = forward_error_bound(matrix, rhs, actual)
    reference = exact_solution(matrix, rhs)
    assert max(abs(Fraction(v) - w) for v, w in zip(actual, reference)) <= bound
    assert bound <= Fraction(1, 10**12)


def test_hidden_filter_equal_subnormal_emissions_preserve_prior():
    result = hidden_filter(
        states=("a", "b"),
        transitions=((1.0, 0.0), (0.0, 1.0)),
        initial=(0.25, 0.75),
        emissions={"rare": (5e-324, 5e-324), "common": (1.0, 1.0)},
        observations=("rare",) * 100,
    )
    assert result["status"] == "AVAILABLE_OFFLINE"
    assert result["posterior"] == pytest.approx({"a": 0.25, "b": 0.75}, abs=1e-11)
    assert all(sum(row.values()) == pytest.approx(1.0, abs=1e-14) for row in result["filters"])


def test_finite_smoothing_overflow_preserves_stochastic_rows():
    model = estimate_markov([], states=("a", "b", "c"), alpha=1e308)
    for row in model.matrix:
        assert row == pytest.approx((1 / 3, 1 / 3, 1 / 3), rel=0, abs=1e-15)


def test_finite_smoothing_overflow_preserves_topology():
    model = estimate_markov(
        [],
        states=("a", "b", "c"),
        absorbing_states=("c",),
        allowed_edges=(("a", "a"), ("a", "b"), ("b", "c"), ("c", "c")),
        alpha=1e308,
    )
    assert model.matrix[0] == (0.5, 0.5, 0.0)
    assert model.matrix[1] == (0.0, 0.0, 1.0)
    assert model.matrix[2] == (0.0, 0.0, 1.0)
