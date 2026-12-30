"""Direct validation of the optional numerical backend."""

import pytest

from app.pif.numpy_backend import forecast

np = pytest.importorskip("numpy")


@pytest.mark.parametrize("steps", [-1, -100, 1.5, True])
def test_invalid_horizon(steps):
    with pytest.raises(ValueError, match="horizon"):
        forecast([[1.0]], [1.0], steps)


@pytest.mark.parametrize("matrix, initial", [([[0.5]], [1.0]), ([[1.0]], [0.5]), ([[-1.0]], [1.0])])
def test_invalid_probability(matrix, initial):
    with pytest.raises(ValueError, match="[Pp]robability"):
        forecast(matrix, initial, 1)


def test_zero_horizon_normalizes_accepted_roundoff():
    assert forecast([[1.0]], [1.0 - 1e-12], 0) == [1.0]


@pytest.mark.parametrize("steps", [0, 1, 2, 17, 1024])
def test_accelerated_forecast_matches_independent_closed_form(steps):
    # Symmetric two-state chain with eigenvalues 1 and 1/2.
    expected = 0.5 + 0.5 * 0.5**steps
    actual = forecast([[0.75, 0.25], [0.25, 0.75]], [1.0, 0.0], steps)
    assert actual == pytest.approx([expected, 1.0 - expected], rel=0, abs=1e-14)
    assert sum(actual) == pytest.approx(1.0, rel=0, abs=1e-14)
