"""Independent finite-sample coverage checks; not real-world calibration."""

import math

import pytest

from app.pif.core import wilson


@pytest.mark.parametrize("n", [100, 200])
@pytest.mark.parametrize("p", [0.1, 0.25, 0.5, 0.75, 0.9])
def test_wilson_binomial_coverage(n, p):
    masses = [
        math.comb(n, k) * p**k * (1 - p) ** (n - k)
        for k in range(n + 1)
    ]
    assert math.fsum(masses) == pytest.approx(1.0, abs=1e-12)
    covered = []
    for k, mass in enumerate(masses):
        lower, upper = wilson(k, n)
        if lower <= p <= upper:
            covered.append(mass)
    # Discrete binomial coverage is not exactly nominal 95 percent.
    assert 0.90 <= math.fsum(covered) <= 0.99
