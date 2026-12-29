"""Bounded offline qualification against exact binary-input rational arithmetic."""

from fractions import Fraction
from itertools import permutations
import random

import pytest

from app.pif.core import _solve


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
        determinant([[targets[i] if j == col else value for j, value in enumerate(row)]
                     for i, row in enumerate(rows)]) / denominator
        for col in range(len(rows))
    ]


@pytest.mark.parametrize("scale", [1e-200, 1.0, 1e200])
def test_exact_reference(scale):
    rng = random.Random(20261230)
    for size in range(1, 5):
        for _ in range(12):
            matrix = [[rng.randint(-3, 3) for _ in range(size)] for _ in range(size)]
            for i, row in enumerate(matrix):
                row[i] = 1 + sum(abs(value) for j, value in enumerate(row) if j != i)
            matrix = [[float(value * scale) for value in row] for row in matrix]
            rhs = [float(rng.randint(-8, 8) * scale) for _ in range(size)]
            expected = exact_solution(matrix, rhs)
            actual = _solve(matrix, rhs)
            error = max(abs(Fraction(value) - reference) for value, reference in zip(actual, expected))
            norm = max(abs(value) for value in expected)
            assert error <= Fraction(1, 10**12) * max(Fraction(1), norm)
