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
