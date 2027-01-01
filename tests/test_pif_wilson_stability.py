"""Regression checks for bounded Monte Carlo sampling intervals."""

import math

import pytest

from app.pif.core import wilson


@pytest.mark.parametrize("z", [-1.0, math.inf, -math.inf, math.nan, True])
def test_invalid_critical_value(z):
    with pytest.raises(ValueError, match="critical value"):
        wilson(5, 10, z)


@pytest.mark.parametrize("successes", [0, 5, 10])
@pytest.mark.parametrize("z", [0.0, 1.959963984540054, 1e154, 1e308])
def test_interval_bounds(successes, z):
    lower, upper = wilson(successes, 10, z)
    assert 0 <= lower <= upper <= 1
    assert lower <= successes / 10 + 1e-15
    assert upper >= successes / 10 - 1e-15


def test_known_reference():
    assert wilson(5, 10) == pytest.approx((0.236593090512564, 0.763406909487436), abs=1e-14)
    assert wilson(5, 10, 1e308) == pytest.approx((0.0, 1.0))
    assert wilson(5, 10, 0.0) == (0.5, 0.5)
