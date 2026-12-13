"""Regression coverage for the isolated hybrid benchmark admission boundary."""

import os
from unittest.mock import patch

import pytest

from scripts.evaluate_hybrid_constraints import run_live


def test_live_admission_requires_explicit_isolation():
    with (
        patch.dict(os.environ, {}, clear=True),
        patch("socket.socket", side_effect=AssertionError("network forbidden")),
    ):
        with pytest.raises(PermissionError, match="Explicit isolated"):
            run_live(limit=1)


@pytest.mark.parametrize("limit,max_nodes", [(0, 3), (13, 3), (True, 3), (1, 0), (1, 10001)])
def test_live_budget_rejected_before_admission(limit, max_nodes):
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ValueError):
            run_live(limit=limit, max_nodes=max_nodes)
