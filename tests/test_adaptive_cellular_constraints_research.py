"""Safety, change-locality and exact-oracle checks for research-only cells."""
from copy import deepcopy
import socket

import pytest

from research import adaptive_cellular_constraints as adaptive
from research.cellular_constraints import oracle


def islands():
    return {"variables": ["a", "b", "c", "d"], "domains": {key: [0, 1, 2] for key in "abcd"},
            "constraints": [{"type": "eq", "vars": ["a", "b"]}, {"type": "eq", "vars": ["c", "d"]}]}


def test_narrow_wakes_only_connected_neighbors_and_repeat_reuses():
    session = adaptive.CellEpisode(islands(), "adaptive", 10000)
    result = session.apply(1, {"a": [1]})
    assert result["domains"] == {"a": [1], "b": [1], "c": [0, 1, 2], "d": [0, 1, 2]}
    assert result["metrics"]["triggered_edges"] == 1
    assert result["metrics"]["edge_visits"] == 2
    assert result["metrics"]["reset_cells"] == 0
    replay = session.apply(1, {"a": [1]})
    assert replay["metrics"]["replayed"]
    repeat = session.apply(2, {"a": [1]})
    noop = session.apply(3, {})
    assert all(row["metrics"]["solver_calls"] == row["metrics"]["edge_visits"] == 0
               for row in (replay, repeat, noop))


def test_widen_recovers_contradiction_only_in_affected_component():
    session = adaptive.CellEpisode(islands(), "adaptive", 10000)
    assert session.apply(1, {"a": []})["answer"]["status"] == "UNSAT"
    result = session.apply(2, {"a": [0, 1, 2]})
    assert result["answer"]["status"] == "SAT"
    assert result["metrics"]["reset_cells"] == 2
    assert result["domains"] == islands()["domains"]


def test_narrowing_already_eliminated_values_needs_no_edge_or_solver():
    problem = islands()
    problem["domains"]["b"] = [1]
    session = adaptive.CellEpisode(problem, "adaptive", 10000)
    assert session.result["domains"]["a"] == [1]
    result = session.apply(1, {"a": [1]})
    assert result["metrics"]["changed_cells"] == 1
    assert result["metrics"]["edge_visits"] == result["metrics"]["solver_calls"] == 0


def test_order_only_change_does_not_wake_neighbors():
    session = adaptive.CellEpisode(islands(), "adaptive", 10000)
    result = session.apply(1, {"a": [2, 1, 0]})
    assert result["domains"]["a"] == [2, 1, 0]
    assert result["metrics"]["edge_visits"] == 0
    assert result["answer"]["assignment"]["a"] == 2


@pytest.mark.parametrize("revision,updates", [
    (0, {}), (True, {}), (2, {}), (10001, {}), (1, {"unknown": [1]}),
    (1, {"a": [True]}), (1, {"a": [1, 1]}), (1, {"a": [1000001]}),
    (1, {"a": "1"}), (1, {"a": list(range(33))}),
])
def test_bad_revision_or_update_keeps_existing_state(revision, updates):
    session = adaptive.CellEpisode(islands(), "adaptive", 10000)
    previous = session.result
    with pytest.raises(ValueError):
        session.apply(revision, updates)
    assert session.result == previous
    assert session.apply(1, {"a": [1]})["revision"] == 1


def test_conflicting_replay_and_stale_event_rejected():
    session = adaptive.CellEpisode(islands(), "adaptive", 10000)
    session.apply(1, {"a": [1]})
    with pytest.raises(ValueError):
        session.apply(1, {"a": [2]})
    session.apply(2, {"b": [1]})
    with pytest.raises(ValueError):
        session.apply(1, {"a": [1]})
    assert session.result["revision"] == 2


def test_partial_round_does_not_carry_stale_pruning():
    session = adaptive.CellEpisode(islands(), "adaptive", 10000, arc_budget=1)
    first = session.apply(1, {"a": []})
    assert not first["metrics"]["converged"]
    recovered = session.apply(2, {"a": [0, 1, 2]})
    assert recovered["metrics"]["reset_cells"] == 4
    assert recovered["metrics"]["edge_visits"] <= 1
    assert recovered["answer"]["status"] == "SAT"


def test_atomic_commit_on_solver_failure_and_snapshot_isolation(monkeypatch):
    problem = islands()
    session = adaptive.CellEpisode(problem, "adaptive", 10000)
    other = adaptive.CellEpisode(problem, "adaptive", 10000)
    before = session.result
    problem["domains"]["a"].clear()
    before["domains"]["a"].clear()
    assert session.result["domains"]["a"] == [0, 1, 2]
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise RuntimeError("synthetic solver failure")
        patch.setattr(adaptive, "solve", fail)
        with pytest.raises(RuntimeError):
            session.apply(1, {"a": [1]})
    assert session.result["revision"] == 0
    assert session.apply(1, {"a": [1]})["answer"]["status"] == "SAT"
    assert other.result["domains"]["a"] == [0, 1, 2]


def test_network_and_gateway_unused(monkeypatch):
    monkeypatch.setenv("ORQEVIA_OTEL_ENABLED", "0")
    def deny(*args, **kwargs):
        raise AssertionError("unexpected network access")
    monkeypatch.setattr(socket.socket, "connect", deny)
    session = adaptive.CellEpisode(islands(), "adaptive", 10000)
    result = session.apply(1, {"a": [1]})
    assert result["answer"]["status"] == "SAT"
    assert not result["answer"]["grants_authority"]


def test_temporal_fixed_points_and_original_oracle():
    for _, _, source, events in adaptive.episodes():
        original = deepcopy(source)
        a = adaptive.CellEpisode(source, "adaptive", 10000)
        b = adaptive.CellEpisode(source, "fresh_worklist", 10000)
        snap = deepcopy(source)
        for rev, (_, update) in enumerate(events, 1):
            snap["domains"].update(update)
            ra, rb = a.apply(rev, update), b.apply(rev, update)
            assert ra["domains"] == rb["domains"]
            expected = oracle(snap)
            assert ra["answer"]["status"] == ("SAT" if expected else "UNSAT")
            assert oracle({**snap, "domains": ra["domains"]}) == expected
            assert not ra["answer"]["production_verified"]
        assert source == original
