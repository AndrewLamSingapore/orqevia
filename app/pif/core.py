"""Pure, deterministic Markov mathematics and explicitly labelled simulation.

No scheduler, authorization, network access, neural runtime or executable model
deserialization lives here. A horizon counts state-change events, not seconds.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import accumulate
from typing import Any, Iterable, Mapping, Sequence


EVIDENCE_KINDS = frozenset({"fixture", "simulation", "observational_unclassified", "observed_production"})
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")


def identifier(value: str) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("invalid stable identifier")
    return value


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def timestamp(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO-8601 string with timezone")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timezone required")
    return parsed.astimezone(timezone.utc).isoformat()


def integer(value: int, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError("invalid nonnegative integer")
    return value


@dataclass(frozen=True)
class Observation:
    state: str
    timestamp: str
    event_id: str

    def __post_init__(self) -> None:
        identifier(self.state)
        identifier(self.event_id)
        object.__setattr__(self, "timestamp", timestamp(self.timestamp))

    def as_dict(self) -> dict[str, str]:
        return {"state": self.state, "timestamp": self.timestamp, "event_id": self.event_id}


@dataclass(frozen=True)
class History:
    entity_id: str
    observations: tuple[Observation, ...]
    evidence_kind: str = "observational_unclassified"

    def __post_init__(self) -> None:
        identifier(self.entity_id)
        if not isinstance(self.observations, tuple) or not self.observations:
            raise ValueError("history requires an immutable, nonempty observation tuple")
        if self.evidence_kind not in EVIDENCE_KINDS:
            raise ValueError("unrecognized evidence kind")
        previous = None
        event_ids = set()
        for row in self.observations:
            if not isinstance(row, Observation):
                raise ValueError("invalid observation")
            if previous is not None and row.timestamp < previous:
                raise ValueError("observations must be chronological")
            if row.event_id in event_ids:
                raise ValueError("duplicate observation event")
            event_ids.add(row.event_id)
            previous = row.timestamp

    def as_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "evidence_kind": self.evidence_kind,
            "observations": [row.as_dict() for row in self.observations],
        }


def validate_histories(histories: Iterable[History]) -> tuple[History, ...]:
    rows = tuple(histories)
    entities: set[str] = set()
    events: set[str] = set()
    for row in rows:
        if not isinstance(row, History) or row.entity_id in entities:
            raise ValueError("invalid or duplicate entity history")
        entities.add(row.entity_id)
        for event in row.observations:
            if event.event_id in events:
                raise ValueError("event reused across histories")
            events.add(event.event_id)
    return rows


def distribution(values: Sequence[float], size: int) -> tuple[float, ...]:
    if len(values) != size:
        raise ValueError("probability dimension mismatch")
    if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 or v > 1 for v in values):
        raise ValueError("invalid probability")
    total = math.fsum(values)
    if not math.isclose(total, 1.0, rel_tol=0, abs_tol=1e-10):
        raise ValueError("probabilities must sum to one")
    return tuple(v / total for v in values)


def _computed_distribution(values: Sequence[float], size: int) -> tuple[float, ...]:
    # Roundoff in a stochastic product can put a component just above one.
    # Keep external input validation strict and tolerate only bounded roundoff.
    return distribution([1.0 if 1.0 < v <= 1.0 + 1e-12 else v for v in values], size)


@dataclass(frozen=True)
class MarkovModel:
    states: tuple[str, ...]
    matrix: tuple[tuple[float, ...], ...]
    counts: tuple[tuple[int, ...], ...]
    absorbing_states: tuple[str, ...]
    alpha: float
    observation_start: str | None
    observation_end: str | None
    evidence_digest: str
    evidence_kinds: tuple[str, ...]
    entity_count: int
    allowed_edges: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        # Freeze nested sequences as well as the dataclass attributes.
        for field in ("states", "absorbing_states", "evidence_kinds"):
            object.__setattr__(self, field, tuple(getattr(self, field)))
        for field in ("matrix", "counts", "allowed_edges"):
            object.__setattr__(self, field, tuple(tuple(row) for row in getattr(self, field)))
        if not self.states or len(set(self.states)) != len(self.states):
            raise ValueError("states must be nonempty and unique")
        for state in self.states:
            identifier(state)
        n = len(self.states)
        if len(self.matrix) != n or len(self.counts) != n:
            raise ValueError("matrix dimension mismatch")
        if type(self.alpha) not in (int, float) or not math.isfinite(self.alpha) or self.alpha < 0:
            raise ValueError("alpha must be finite and nonnegative")
        for probs, counts in zip(self.matrix, self.counts):
            distribution(probs, n)
            if len(counts) != n or any(type(c) is not int or c < 0 for c in counts):
                raise ValueError("invalid transition counts")
        state_set = set(self.states)
        absorbing_set = set(self.absorbing_states)
        if not absorbing_set <= state_set:
            raise ValueError("unknown absorbing state")
        allowed = set(self.allowed_edges)
        if not allowed or any(a not in state_set or b not in state_set for a, b in allowed):
            raise ValueError("invalid transition topology")
        for i, state in enumerate(self.states):
            for j, target in enumerate(self.states):
                if (state, target) not in allowed and (self.matrix[i][j] or self.counts[i][j]):
                    raise ValueError("probability outside permitted topology")
            if state in absorbing_set:
                if any(self.matrix[i][j] != float(i == j) for j in range(n)):
                    raise ValueError("absorbing state is not exact")
        if not re.fullmatch(r"[0-9a-f]{64}", self.evidence_digest):
            raise ValueError("invalid evidence digest")
        if not set(self.evidence_kinds) <= EVIDENCE_KINDS:
            raise ValueError("invalid evidence provenance")
        integer(self.entity_count)
        if (self.observation_start is None) != (self.observation_end is None):
            raise ValueError("incomplete observation period")
        if self.observation_start is not None:
            if timestamp(self.observation_start) > timestamp(self.observation_end):
                raise ValueError("invalid observation period")

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": "orqevia.pif.markov.v1",
            "states": list(self.states),
            "matrix": [list(r) for r in self.matrix],
            "counts": [list(r) for r in self.counts],
            "absorbing_states": list(self.absorbing_states),
            "alpha": self.alpha,
            "observation_start": self.observation_start,
            "observation_end": self.observation_end,
            "evidence_digest": self.evidence_digest,
            "evidence_kinds": list(self.evidence_kinds),
            "entity_count": self.entity_count,
            "allowed_edges": [list(e) for e in self.allowed_edges],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> MarkovModel:
        keys = {
            "schema",
            "states",
            "matrix",
            "counts",
            "absorbing_states",
            "alpha",
            "observation_start",
            "observation_end",
            "evidence_digest",
            "evidence_kinds",
            "entity_count",
            "allowed_edges",
        }
        if set(value) != keys or value.get("schema") != "orqevia.pif.markov.v1":
            raise ValueError("unsupported model schema")
        return cls(
            tuple(value["states"]),
            tuple(tuple(r) for r in value["matrix"]),
            tuple(tuple(r) for r in value["counts"]),
            tuple(value["absorbing_states"]),
            value["alpha"],
            value["observation_start"],
            value["observation_end"],
            value["evidence_digest"],
            tuple(value["evidence_kinds"]),
            value["entity_count"],
            tuple(tuple(e) for e in value["allowed_edges"]),
        )

    @property
    def version(self) -> str:
        return digest(self.as_dict())

    @property
    def transition_count(self) -> int:
        return sum(sum(row) for row in self.counts)

    def initial(self, start: str | Mapping[str, float]) -> tuple[float, ...]:
        if isinstance(start, str):
            if start not in self.states:
                raise ValueError("unknown state")
            return tuple(float(state == start) for state in self.states)
        if not isinstance(start, Mapping) or set(start) - set(self.states):
            raise ValueError("invalid initial distribution")
        return distribution([start.get(state, 0.0) for state in self.states], len(self.states))

    def forecast(self, start: str | Mapping[str, float], steps: int) -> dict[str, float]:
        integer(steps)
        current = self.initial(start)
        if steps == 0:
            return dict(zip(self.states, current))
        matrix = tuple(distribution(row, len(self.states)) for row in self.matrix)
        # The operational eight-state model stays on the existing path. Wider
        # models can opt into the already-installed numerical backend after
        # service-level benchmarks; no mandatory native module is introduced.
        if len(self.states) >= 24 and steps >= 2 and os.getenv('ORQEVIA_PIF_NUMPY_ENABLED', '0') == '1':
            try:
                from .numpy_backend import forecast as numpy_forecast
                return dict(zip(self.states, numpy_forecast(matrix, current, steps)))
            except (ImportError, ValueError, ArithmeticError):
                pass  # Original validated implementation remains available.
        # Exponentiation avoids a horizon-sized loop. Matrix multiplication is
        # intentionally CPU/stdlib for these small discrete state models.
        power = matrix
        exponent = steps
        while exponent:
            if exponent & 1:
                current = _computed_distribution(
                    [
                        math.fsum(current[i] * power[i][j] for i in range(len(self.states)))
                        for j in range(len(self.states))
                    ],
                    len(self.states),
                )
            exponent >>= 1
            if exponent:
                power = tuple(
                    _computed_distribution(
                        [
                            math.fsum(power[i][k] * power[k][j] for k in range(len(self.states)))
                            for j in range(len(self.states))
                        ],
                        len(self.states),
                    )
                    for i in range(len(self.states))
                )
        return dict(zip(self.states, current))

    def unsupported_states(
        self, start: str | Mapping[str, float], steps: int, minimum_observations: int = 1
    ) -> list[str]:
        """Find reachable unobserved rows before a requested horizon, not after it."""
        integer(steps)
        integer(minimum_observations, minimum=1)
        reachable = {self.states[i] for i, p in enumerate(self.initial(start)) if p > 0}
        state_index = {state: i for i, state in enumerate(self.states)}
        absorbing_set = set(self.absorbing_states)
        unsupported = set()
        seen: set[str] = set()
        for _ in range(min(steps, len(self.states))):
            next_states = set()
            for state in reachable - seen:
                i = state_index[state]
                if state not in absorbing_set and sum(self.counts[i]) < minimum_observations:
                    unsupported.add(state)
                next_states.update(self.states[j] for j, p in enumerate(self.matrix[i]) if p > 0)
            seen.update(reachable)
            reachable = next_states
            if not reachable - seen:
                break
        return sorted(unsupported)


def estimate_markov(
    histories: Iterable[History],
    *,
    states: Sequence[str],
    absorbing_states: Sequence[str] = (),
    alpha: float = 0.5,
    allowed_edges: Iterable[tuple[str, str]] | None = None,
    since: str | None = None,
    until: str | None = None,
) -> MarkovModel:
    rows = sorted(validate_histories(histories), key=lambda h: h.entity_id)
    names = tuple(states)
    if not names or len(names) != len(set(names)):
        raise ValueError("states must be unique and nonempty")
    for state in names:
        identifier(state)
    absorbing_set = set(absorbing_states)
    absorbing = tuple(sorted(absorbing_set))
    if not absorbing_set <= set(names):
        raise ValueError("unknown absorbing states")
    if type(alpha) not in (int, float) or not math.isfinite(alpha) or alpha < 0:
        raise ValueError("invalid smoothing alpha")
    edges = (
        set(allowed_edges)
        if allowed_edges is not None
        else {(a, b) for a in names for b in names if a not in absorbing_set or a == b}
    )
    state_index = {state: i for i, state in enumerate(names)}
    if any(a not in state_index or b not in state_index for a, b in edges):
        raise ValueError("unknown state in topology")
    successors = {state: set() for state in names}
    for source, target in edges:
        successors[source].add(target)
    for state in names:
        if not successors[state]:
            raise ValueError("state has no permitted successors")
        if state in absorbing_set and successors[state] != {state}:
            raise ValueError("absorbing topology has outgoing transition")
    lower = timestamp(since) if since else None
    upper = timestamp(until) if until else None
    if lower and upper and lower > upper:
        raise ValueError("invalid time window")
    counts = [[0 for _ in names] for _ in names]
    evidence_hash = hashlib.sha256(b"[")
    first_transition = True
    first_observed = None
    last_observed = None
    kinds = set()
    entities = set()
    for history in rows:
        for observation in history.observations:
            if observation.state not in state_index:
                raise ValueError("unknown observed state")
        for source, target in zip(history.observations, history.observations[1:]):
            if (source.state, target.state) not in edges:
                raise ValueError("observation violates transition topology")
            # Both observations must be in the training window; do not smuggle
            # a pre-window state or post-cutoff outcome into the fit.
            if lower and source.timestamp < lower or upper and target.timestamp > upper:
                continue
            counts[state_index[source.state]][state_index[target.state]] += 1
            if not first_transition:
                evidence_hash.update(b",")
            evidence_hash.update(
                canonical([history.entity_id, history.evidence_kind, source.as_dict(), target.as_dict()]).encode()
            )
            first_transition = False
            if first_observed is None or source.timestamp < first_observed:
                first_observed = source.timestamp
            if last_observed is None or target.timestamp > last_observed:
                last_observed = target.timestamp
            kinds.add(history.evidence_kind)
            entities.add(history.entity_id)
    evidence_hash.update(b"]")
    matrix = []
    for i, state in enumerate(names):
        if state in absorbing_set:
            matrix.append(tuple(float(i == j) for j in range(len(names))))
            continue
        permitted = {state_index[target] for target in successors[state]}
        total = sum(counts[i]) + alpha * len(permitted)
        if not math.isfinite(total):
            # Scale before summation when finite smoothing weights overflow.
            scale = max(alpha, max(counts[i]))
            weights = tuple(counts[i][j] / scale + alpha / scale if j in permitted else 0.0 for j in range(len(names)))
            denominator = math.fsum(weights)
            row = tuple(weight / denominator for weight in weights)
        elif total:
            row = tuple((counts[i][j] + alpha) / total if j in permitted else 0.0 for j in range(len(names)))
        else:
            # A normalized computational prior is not an evidence-backed row.
            row = tuple(1.0 / len(permitted) if j in permitted else 0.0 for j in range(len(names)))
        matrix.append(row)
    return MarkovModel(
        names,
        tuple(matrix),
        tuple(tuple(r) for r in counts),
        absorbing,
        alpha,
        first_observed,
        last_observed,
        evidence_hash.hexdigest(),
        tuple(sorted(kinds)),
        len(entities),
        tuple(sorted(edges)),
    )


def simulate(
    model: MarkovModel, start: str | Mapping[str, float], *, steps: int, samples: int, seed: int,
    retain_trajectories: bool = True,
) -> dict[str, Any]:
    integer(steps)
    integer(samples, minimum=1)
    integer(seed)
    if type(retain_trajectories) is not bool:
        raise ValueError("retain_trajectories must be boolean")
    rng = random.Random(seed)
    initial = model.initial(start)
    final = [0] * len(model.states)
    trajectories = []
    population = range(len(model.states))
    initial_cumulative = tuple(accumulate(initial))
    row_cumulative = {}
    for _ in range(samples):
        state = rng.choices(population, cum_weights=initial_cumulative, k=1)[0]
        trajectory = [model.states[state]] if retain_trajectories else []
        for _ in range(steps):
            cumulative = row_cumulative.get(state)
            if cumulative is None:
                cumulative = row_cumulative[state] = tuple(accumulate(distribution(model.matrix[state], len(model.states))))
            state = rng.choices(population, cum_weights=cumulative, k=1)[0]
            if retain_trajectories:
                trajectory.append(model.states[state])
        final[state] += 1
        if retain_trajectories:
            trajectories.append(trajectory)
    frequencies = {state: final[i] / samples for i, state in enumerate(model.states)}
    # Wilson intervals quantify Monte Carlo sampling variation, not model or
    # real-world uncertainty. The latter remains separately unvalidated.
    intervals = {state: list(wilson(final[i], samples)) for i, state in enumerate(model.states)}
    return {
        "seed": seed,
        "samples": samples,
        "trajectories": trajectories,
        "final_distribution": frequencies,
        "analytic_distribution": model.forecast(start, steps),
        "monte_carlo_95pct_intervals": intervals,
        "interval_scope": "MONTE_CARLO_SAMPLING_ONLY",
        "causal_intervention": False,
    }


def wilson(successes: int, observations: int, z: float = 1.959963984540054) -> tuple[float, float]:
    integer(successes)
    integer(observations, minimum=1)
    if successes > observations:
        raise ValueError("successes exceed observations")
    if type(z) not in (int, float) or not math.isfinite(z) or z < 0:
        raise ValueError("invalid Wilson critical value")
    p = successes / observations
    t = z / math.sqrt(observations)
    # Normalize before squaring to avoid overflow for large finite z.
    norm = math.hypot(1.0, t)
    a = 1.0 / norm
    b = t / norm
    center = p * a * a + 0.5 * b * b
    radius = b * math.hypot(a * math.sqrt(p * (1 - p)), 0.5 * b)
    return max(0.0, center - radius), min(1.0, center + radius)


def _solve(matrix: Sequence[Sequence[float]], rhs: Sequence[float]) -> list[float]:
    return _solve_many(matrix, [rhs])[0]


def _solve_many(matrix: Sequence[Sequence[float]], right_sides: Sequence[Sequence[float]]) -> list[list[float]]:
    size = len(matrix)
    width = len(right_sides)
    if any(len(row) != size for row in matrix) or any(len(rhs) != size for rhs in right_sides):
        raise ValueError("invalid linear system dimensions")
    if not all(math.isfinite(value) for row in matrix for value in row) or not all(
        math.isfinite(value) for rhs in right_sides for value in rhs
    ):
        raise ValueError("nonfinite linear system")
    augmented = []
    for i, row in enumerate(matrix):
        scale = max(abs(value) for value in row)
        if scale == 0:
            raise ValueError("singular system; zero coefficient row")
        scaled = [value / scale for value in row] + [rhs[i] / scale for rhs in right_sides]
        if not all(math.isfinite(value) for value in scaled):
            raise ValueError("nonfinite scaled linear system")
        augmented.append(scaled)
    # Track the inverse of the equilibrated coefficient matrix during elimination.
    coefficient_norm = max((math.fsum(abs(v) for v in row[:size]) for row in augmented), default=0.0)
    for i, row in enumerate(augmented):
        row.extend(float(i == j) for j in range(size))
    for col in range(size):
        pivot = max(range(col, size), key=lambda row: abs(augmented[row][col]))
        if abs(augmented[pivot][col]) < 1e-12:
            raise ValueError("singular system; unique finite solution unsupported")
        augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        divisor = augmented[col][col]
        augmented[col] = [value / divisor for value in augmented[col]]
        for row in range(size):
            if row != col:
                factor = augmented[row][col]
                if factor != 0.0:
                    augmented[row] = [a - factor * b for a, b in zip(augmented[row], augmented[col])]
    if not all(math.isfinite(value) for row in augmented for value in row):
        raise ValueError("nonfinite elimination result")
    try:
        inverse_norm = max((math.fsum(abs(v) for v in row[size + width:]) for row in augmented), default=0.0)
    except OverflowError as exc:
        raise ValueError("ill-conditioned linear system; inverse norm overflow") from exc
    condition = coefficient_norm * inverse_norm
    if not math.isfinite(condition) or condition > 1e10:
        raise ValueError("ill-conditioned linear system; reliable solution unsupported")
    solutions = []
    for j, rhs in enumerate(right_sides):
        solution = [row[size + j] for row in augmented]
        if not all(math.isfinite(value) for value in solution):
            raise ValueError("nonfinite linear solution")
        max_backward_error = 0.0
        for row, target in zip(matrix, rhs):
            row_scale = max(abs(value) for value in row)
            target /= row_scale
            products = [(a / row_scale) * x for a, x in zip(row, solution)]
            if not all(math.isfinite(value) for value in products):
                raise ValueError("nonfinite linear residual")
            scale = max(abs(target), max((abs(value) for value in products), default=0.0))
            if scale == 0.0:
                continue
            scaled_products = [value / scale for value in products]
            scaled_target = target / scale
            residual = abs(math.fsum(scaled_products) - scaled_target)
            magnitude = abs(scaled_target) + math.fsum(abs(value) for value in scaled_products)
            backward_error = residual / magnitude
            if backward_error > 1e-10:
                raise ValueError("linear solution residual exceeds tolerance")
            max_backward_error = max(max_backward_error, backward_error)
        # Componentwise backward error is also a bound on normwise backward
        # error for the row-equilibrated system. Reject excessive amplification.
        if 2.0 * condition * max_backward_error > 1e-6:
            raise ValueError("linear solution sensitivity exceeds error budget")
        solutions.append(solution)
    return solutions


def absorbing_analysis(model: MarkovModel) -> dict[str, Any]:
    transition = tuple(distribution(row, len(model.states)) for row in model.matrix)
    absorbing = [
        i for i, state in enumerate(model.states) if all(p == float(i == j) for j, p in enumerate(transition[i]))
    ]
    transient = [i for i in range(len(model.states)) if i not in absorbing]
    if not absorbing:
        return {"status": "NOT_APPLICABLE", "reason": "NO_ABSORBING_STATES"}
    # Every nonabsorbing state must reach absorption; otherwise I-Q is singular
    # and a finite expected absorption time cannot be asserted for all states.
    reachable = set(absorbing)
    pending = list(absorbing)
    while pending and len(reachable) < len(model.states):
        target = pending.pop()
        for source in transient:
            if source not in reachable and transition[source][target] > 0:
                reachable.add(source)
                pending.append(source)
    if len(reachable) != len(model.states):
        return {"status": "UNAVAILABLE", "reason": "NONABSORBING_CLOSED_CLASS"}
    matrix = [[float(i == j) - transition[i][j] for j in transient] for i in transient]
    try:
        expected, *columns = _solve_many(
            matrix, [[1.0] * len(transient)] + [[transition[i][j] for i in transient] for j in absorbing]
        )
        probabilities = dict(zip((model.states[j] for j in absorbing), columns))
    except ValueError:
        return {"status": "UNAVAILABLE", "reason": "NUMERICALLY_SINGULAR_ABSORPTION_SYSTEM"}
    validated = {}
    for position, i in enumerate(transient):
        values = [probabilities[model.states[j]][position] for j in absorbing]
        if (
            not math.isfinite(expected[position])
            or expected[position] < 1.0 - 1e-10
            or any(not math.isfinite(p) or p < -1e-10 or p > 1.0 + 1e-10 for p in values)
            or not math.isclose(math.fsum(values), 1.0, rel_tol=0, abs_tol=1e-10)
        ):
            return {"status": "UNAVAILABLE", "reason": "INVALID_ABSORPTION_SOLUTION"}
        try:
            validated[i] = distribution([min(1.0, max(0.0, p)) for p in values], len(absorbing))
        except ValueError:
            return {"status": "UNAVAILABLE", "reason": "INVALID_ABSORPTION_SOLUTION"}
    positions = {i: position for position, i in enumerate(transient)}
    result = {}
    for i, state in enumerate(model.states):
        position = positions.get(i)
        result[state] = {
            "expected_state_changes_to_absorption": expected[position] if position is not None else 0.0,
            "absorption_probabilities": {
                model.states[j]: validated[i][k]
                if position is not None
                else float(i == j)
                for k, j in enumerate(absorbing)
            },
        }
    return {"status": "AVAILABLE", "states": result}


def _irreducible(matrix: Sequence[Sequence[float]]) -> bool:
    """Two graph traversals suffice for strong connectivity of a dense matrix.

    Every vertex must be reachable from vertex zero and must reach vertex zero
    in the original graph (equivalently, be reachable in the reversed graph).
    Positive transitions alone define edges, including arbitrarily small ones.
    Each traversal scans at most n rows or columns: O(n²) time, O(n) workspace.
    """
    size = len(matrix)
    for reverse in (False, True):
        seen = {0}
        pending = [0]
        while pending and len(seen) < size:
            index = pending.pop()
            neighbors = (matrix[j][index] for j in range(size)) if reverse else matrix[index]
            for j, probability in enumerate(neighbors):
                if probability > 0 and j not in seen:
                    seen.add(j)
                    pending.append(j)
        if len(seen) != size:
            return False
    return True


def stationary_distribution(model: MarkovModel) -> dict[str, Any]:
    transition = tuple(distribution(row, len(model.states)) for row in model.matrix)
    # Distinguish a stationary solution from convergence of P^n. A periodic
    # irreducible chain has a unique stationary law but no general pointwise limit.
    size = len(model.states)
    if not _irreducible(transition):
        return {"status": "NOT_APPLICABLE", "reason": "REDUCIBLE_CHAIN_NO_UNIQUE_LAW_ASSERTED"}
    matrix = [[transition[j][i] - float(i == j) for j in range(size)] for i in range(size)]
    matrix[-1] = [1.0] * size
    try:
        solution = _solve(matrix, [0.0] * (size - 1) + [1.0])
        if any(not math.isfinite(p) or p < -1e-10 or p > 1.0 + 1e-10 for p in solution):
            return {"status": "UNAVAILABLE", "reason": "INVALID_STATIONARY_SOLUTION"}
        probs = distribution([min(1.0, max(0.0, value)) for value in solution], size)
    except ValueError:
        return {"status": "UNAVAILABLE", "reason": "NUMERICALLY_SINGULAR_STATIONARY_SYSTEM"}
    residual = max(abs(math.fsum(probs[i] * transition[i][j] for i in range(size)) - probs[j]) for j in range(size))
    if not math.isfinite(residual) or residual > 1e-10:
        return {"status": "UNAVAILABLE", "reason": "STATIONARY_RESIDUAL_EXCEEDS_TOLERANCE"}
    return {
        "status": "AVAILABLE",
        "probabilities": dict(zip(model.states, probs)),
        "residual": residual,
        "limiting_distribution_claimed": False,
    }


def hidden_filter(
    *,
    states: Sequence[str],
    transitions: Sequence[Sequence[float]],
    initial: Sequence[float],
    emissions: Mapping[str, Sequence[float]],
    observations: Sequence[str],
) -> dict[str, Any]:
    """Scaled forward filtering for an explicitly supplied, offline HMM.

    Emission maps are observation -> P(observation | hidden state), and each
    hidden-state emission column must sum to one across all observations.
    There is no fit, calibration, deployment or causal claim in this function.
    """
    names = tuple(states)
    if not names or len(set(names)) != len(names):
        raise ValueError("invalid hidden states")
    for name in names:
        identifier(name)
    size = len(names)
    if len(transitions) != size:
        raise ValueError("invalid transition dimension")
    matrix = [distribution(row, size) for row in transitions]
    belief = distribution(initial, size)
    if not emissions or any(len(row) != size for row in emissions.values()):
        raise ValueError("invalid emission dimension")
    for name in emissions:
        identifier(name)
    emission_names = tuple(emissions)
    columns = tuple(
        distribution([emissions[name][i] for name in emission_names], len(emission_names))
        for i in range(size)
    )
    normalized_emissions = {
        name: tuple(column[j] for column in columns)
        for j, name in enumerate(emission_names)
    }
    def log_probability(value: float) -> float:
        return math.log(value) if value > 0 else -math.inf

    def log_sum(values: Sequence[float]) -> float:
        peak = max(values)
        if peak == -math.inf:
            return peak
        return peak + math.log(math.fsum(math.exp(value - peak) for value in values))

    log_matrix = tuple(tuple(log_probability(p) for p in row) for row in matrix)
    log_belief = tuple(log_probability(p) for p in belief)
    log_emissions = {
        name: tuple(log_probability(p) for p in row)
        for name, row in normalized_emissions.items()
    }
    log_likelihood = 0.0
    filters = []
    for index, observation in enumerate(observations):
        if observation not in log_emissions:
            raise ValueError("unknown observation")
        prior = (
            log_belief
            if index == 0
            else tuple(log_sum([log_belief[i] + log_matrix[i][j] for i in range(size)]) for j in range(size))
        )
        log_weights = tuple(p + e for p, e in zip(prior, log_emissions[observation]))
        peak = max(log_weights)
        if peak == -math.inf:
            return {
                "status": "IMPOSSIBLE_OBSERVATION",
                "log_likelihood": None,
                "filters": filters,
                "forecasting_quality": "NOT_VALIDATED",
            }
        shifted = tuple(value - peak for value in log_weights)
        correction = math.log(math.fsum(math.exp(value) for value in shifted))
        scale = peak + correction
        log_belief = tuple(value - correction for value in shifted)
        belief = _computed_distribution([math.exp(value) for value in log_belief], size)
        log_likelihood += scale
        filters.append(dict(zip(names, belief)))
    return {
        "status": "AVAILABLE_OFFLINE",
        "log_likelihood": log_likelihood,
        "filters": filters,
        "posterior": dict(zip(names, belief)),
        "forecasting_quality": "NOT_VALIDATED",
    }
