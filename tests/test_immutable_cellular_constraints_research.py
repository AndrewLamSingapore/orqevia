"""Contract parity and ownership isolation for immutable research revisions."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
import json

import pytest

from app.hyper_inference.hybrid_constraints import normalize_problem
from research.adaptive_cellular_constraints import CellEpisode
from research.immutable_cellular_constraints import ImmutableCellEpisode, RevisionSnapshot, _clone_result, independent_support
from research.cellular_constraints import oracle


def problem():
    return {"variables": ["a", "b", "c", "d"], "domains": {key: [0, 1, 2] for key in "abcd"},
            "constraints": [{"type": "eq", "vars": ["a", "b"]}, {"type": "eq", "vars": ["c", "d"]}]}


@pytest.mark.parametrize("kernel", ["adaptive", "fresh_worklist"])
def test_structural_sharing_and_immutable_graph(kernel):
    candidate = ImmutableCellEpisode(problem(), kernel, 10000)
    before = candidate.snapshot
    updated = candidate.apply(1, {"a": [1]})
    after = candidate.snapshot
    assert after.variables is before.variables and after.constraints is before.constraints
    assert after.domains[0] is not before.domains[0]
    assert all(after.domains[i] is before.domains[i] for i in (1, 2, 3))
    assert after.domains[0] == (1,)
    assert updated["domains"]["a"] == [1]
    assert before.domains[0] == (0, 1, 2)
    with pytest.raises(FrozenInstanceError):
        after.revision = 9
    assert after.encoded_bytes == len(json.dumps({**problem(), "domains": {**problem()["domains"], "a": [1]}}))
    candidate.apply(2, {"a": [1]})
    assert candidate.snapshot.domains is after.domains


@pytest.mark.parametrize("bad", [[False, 1, 2], [0.0, 1, 2], [0, 1, 1], [0, 1, 2, 1000001], "012",
                                  tuple(range(3)), list(range(33)), [None], [float("nan")]])
def test_invalid_domain_rejected_by_both_and_revision_commit_unchanged(bad):
    candidates = [CellEpisode(problem(), "adaptive", 10000), ImmutableCellEpisode(problem(), "adaptive", 10000)]
    for candidate in candidates:
        before = candidate.result
        with pytest.raises(ValueError):
            candidate.apply(1, {"a": bad})
        assert candidate.result == before
        assert candidate.apply(1, {"a": [1]})["revision"] == 1


def test_projection_validates_whole_encoded_size_at_boundary():
    names = [f"v{i:02}" + "x"*29 for i in range(16)]
    p = {"variables": names, "domains": {key: [0] for key in names}, "constraints": []}
    template = {"type": "eq", "vars": names}
    for _ in range(32):
        candidate = {**p, "constraints": p["constraints"] + [deepcopy(template)]}
        if len(json.dumps(candidate)) > 8192:
            break
        p = candidate
    normalized = normalize_problem(p)
    snap = RevisionSnapshot.from_validated(normalized)
    assert snap.encoded_bytes <= 8192
    expanded = {key: list(range(32)) for key in names}
    assert len(json.dumps({**p, "domains": expanded})) > 8192
    with pytest.raises(ValueError):
        snap.update(1, expanded)
    with pytest.raises(ValueError):
        normalize_problem({**p, "domains": expanded})
    # Find a valid domain replacement whose aggregate encoding reaches the
    # exact cap, or the closest reachable representable byte below it.
    current = snap
    working = deepcopy(p)
    for key in names:
        for count in range(1, 33):
            values = list(range(-1000000, -1000000 + count))
            tentative = {**working, "domains": {**working["domains"], key: values}}
            expected = len(json.dumps(tentative))
            if expected > 8192:
                with pytest.raises(ValueError):
                    current.update(1, {key: values})
                break
            updated, _ = current.update(1, {key: values})
            assert updated.encoded_bytes == expected
            assert normalize_problem(tentative) == tentative
            working, current = tentative, updated
    assert 8180 <= current.encoded_bytes <= 8192


def test_exact_snapshot_size_and_result_parity_on_restore():
    p = problem()
    a = CellEpisode(p, "adaptive", 10000)
    b = ImmutableCellEpisode(p, "adaptive", 10000)
    staged = deepcopy(p)
    for revision, delta in enumerate([{"a": []}, {"a": [0, 1, 2]}, {"a": [2, 1, 0]}, {"d": [-1000000]},
                                      {"d": [0, 1, 2]}, {}], 1):
        staged["domains"].update(delta)
        assert a.apply(revision, delta) == b.apply(revision, delta)
        assert b.snapshot.encoded_bytes == len(json.dumps(staged))


def test_replay_invalid_revision_and_return_value_isolation():
    p = problem()
    candidate = ImmutableCellEpisode(p, "adaptive", 10000)
    update = {"a": [1]}
    result = candidate.apply(1, update)
    result["answer"]["assignment"]["a"] = 999
    result["answer"]["trace"].append("tampered")
    result["domains"]["a"].append(999)
    result["metrics"]["solver_calls"] = 999
    update["a"].append(2)
    assert candidate.snapshot.domains[0] == (1,)
    replay = candidate.apply(1, {"a": [1]})
    assert replay["metrics"]["replayed"] and replay["answer"]["assignment"]["a"] == 1
    assert 999 not in replay["domains"]["a"] and "tampered" not in replay["answer"]["trace"]
    for rev, data in [(1, {"a": [2]}), (3, {}), (True, {}), (0, {}), (10001, {}), (2, {"bad": [0]})]:
        with pytest.raises(ValueError):
            candidate.apply(rev, data)
    assert candidate.snapshot.revision == 1


def test_unknown_result_shape_uses_general_detached_copy():
    session = ImmutableCellEpisode(problem(), "adaptive", 10000)
    original = session.result
    original["answer"]["unexpected"] = [{"nested": [1]}]
    cloned = _clone_result(original)
    cloned["answer"]["unexpected"][0]["nested"].append(2)
    assert original["answer"]["unexpected"][0]["nested"] == [1]
    original["answer"].pop("assignment")
    assert _clone_result(original) == original


def test_component_oracle_agrees_with_exhaustive_original():
    p = problem()
    sat, support = independent_support(p)
    witnesses = oracle(p)
    assert sat is bool(witnesses)
    assert support == {key: {w[key] for w in witnesses} for key in p["variables"]}
    p["domains"]["a"] = []
    assert independent_support(p) == (False, {})
