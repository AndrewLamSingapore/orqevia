"""A bounded forecast composition on the existing operational DAG."""

from datetime import date, datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .agent_registry import canonical_agent_id
from .artifact_factory import ArtifactFactory
from .fabric_research import WORLD_UNEMPLOYMENT_INDICATOR, fetch_world_unemployment
from .predictive_intelligence import forecast_annual_rate
from .workflow_engine import Task, execute

TEMPLATE = "world-unemployment-forecast.v1"


def objective_year(objective):
    normalized = " ".join(objective.casefold().split()).rstrip(".")
    match = re.fullmatch(r"forecast (?:world|global) unemployment(?: in ([0-9]{4}))?", normalized)
    return (True, int(match[1]) if match[1] else None) if match else (False, None)


class HistoricalEstimate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    year: int = Field(ge=1991, le=2090)
    value: float = Field(ge=0, le=100, allow_inf_nan=False)


class SuppliedSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_url: str = Field(min_length=12, max_length=512)
    vintage_date: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    rows: list[HistoricalEstimate] = Field(min_length=25, max_length=100)


class ForecastWorkflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    objective: str = Field(min_length=1, max_length=1000)
    target_year: int = Field(ge=2016, le=2093)
    historical_cutoff: int = Field(ge=2015, le=2090)
    source_mode: Literal["world_bank", "supplied_snapshot"]
    snapshot: SuppliedSnapshot | None = None

    @model_validator(mode="after")
    def check_request(self):
        recognized, year = objective_year(self.objective)
        today = datetime.now(timezone.utc).date()
        if (
            not recognized
            or year is not None
            and year != self.target_year
            or not 1 <= self.target_year - self.historical_cutoff <= 3
            or self.historical_cutoff >= today.year
        ):
            raise ValueError("Invalid forecast objective, horizon or cutoff")
        if (self.source_mode == "supplied_snapshot") != (self.snapshot is not None):
            raise ValueError("Source mode and snapshot must agree")
        if self.snapshot is not None:
            url = urlsplit(self.snapshot.source_url)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username is not None
                or url.password is not None
                or url.port not in (None, 443)
                or url.query
                or url.fragment
                or any(ord(char) < 33 or char == "\\" for char in self.snapshot.source_url)
            ):
                raise ValueError("Public HTTPS snapshot reference required; no query or credentials")
            vintage = date.fromisoformat(self.snapshot.vintage_date)
            if not self.historical_cutoff < vintage.year < self.target_year or vintage > today:
                raise ValueError("Snapshot vintage must precede target and follow historical cutoff")
        return self


def tasks():
    return (
        Task(
            "research",
            (),
            canonical_agent_id("research"),
            "research",
            input_keys=("request",),
            output_keys=("source", "rows"),
        ),
        Task(
            "validate_history",
            ("research",),
            canonical_agent_id("data-quality"),
            "validate_history",
            input_keys=("cutoff", "target"),
            output_keys=("source", "rows", "snapshot_sha256"),
        ),
        Task(
            "predict",
            ("validate_history",),
            canonical_agent_id("forecast"),
            "predict",
            input_keys=("target",),
            output_keys=("forecast",),
        ),
        Task(
            "verify",
            ("research", "validate_history", "predict"),
            canonical_agent_id("verification"),
            "verify",
            input_keys=("target", "cutoff"),
            output_keys=("arithmetic", "historical_gate"),
        ),
        Task(
            "deliver",
            ("validate_history", "predict", "verify"),
            canonical_agent_id("verification"),
            "deliver",
            authority_class="R1",
            input_keys=(),
            output_keys=("artifact", "validation", "qualification"),
        ),
    )


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _history(packet, cutoff, target):
    rows, source = packet["rows"], packet["source"]
    if (
        type(rows) is not list
        or not 25 <= len(rows) <= 100
        or source["indicator"] != WORLD_UNEMPLOYMENT_INDICATOR
        or source["geography"] != "WLD"
        or not cutoff < date.fromisoformat(source["vintage_date"]).year < target
    ):
        raise ValueError("Historical source contract mismatch")
    for row in rows:
        if (
            type(row) is not dict
            or set(row) != {"year", "value"}
            or type(row["year"]) is not int
            or type(row["value"]) not in (int, float)
            or not 0 <= row["value"] <= 100
        ):
            raise ValueError("Invalid estimate")
    ordered = sorted(rows, key=lambda row: row["year"])
    if [row["year"] for row in ordered] != list(range(1991, cutoff + 1)):
        raise ValueError("Missing, duplicate or nonhistorical years")
    snapshot = {"source": source, "rows": ordered}
    return {**snapshot, "snapshot_sha256": digest(snapshot)}


def reproduce(original, accepted, output, target, cutoff):
    """Independent exact rational oracle over original data; no producer calls."""
    values = {row["year"]: Fraction(str(row["value"])) for row in original["rows"]}
    if (
        len(values) != len(original["rows"])
        or set(values) != set(range(1991, cutoff + 1))
        or accepted["source"] != original["source"]
        or accepted["rows"] != sorted(original["rows"], key=lambda row: row["year"])
        or accepted["snapshot_sha256"] != digest({"source": accepted["source"], "rows": accepted["rows"]})
    ):
        raise ValueError("History handoff mismatch")
    h = target - cutoff
    first, end = cutoff - 9, cutoff - 9 - h
    calibration = sorted(abs(values[y] - values[y - h]) for y in range(1995 + h, end + 1))
    held = [abs(values[y] - values[y - h]) for y in range(first, cutoff + 1)]
    rank = math.ceil(Fraction(4, 5) * (len(calibration) + 1))
    radius = calibration[rank - 1]
    hits = sum(error <= radius for error in held)
    drift = []
    for y in range(first, cutoff + 1):
        origin = y - h
        candidate = values[origin] + h * (values[origin] - values[1991]) / (origin - 1991)
        drift.append(abs(values[y] - min(100, max(0, candidate))))
    expected = {
        "method": "annual_rate_persistence_v1",
        "target_year": target,
        "historical_cutoff": cutoff,
        "horizon_years": h,
        "point_percent": float(values[cutoff]),
        "empirical_lower_percent": float(max(0, values[cutoff] - radius)),
        "empirical_upper_percent": float(min(100, values[cutoff] + radius)),
        "empirical_radius_pp": float(radius),
        "descriptive_coverage_target": 0.8,
        "calibration_count": len(calibration),
        "calibration_last_target": end,
        "holdout_first_target": first,
        "holdout_count": 10,
        "holdout_coverage_count": hits,
        "holdout_mae_pp": float(sum(held) / 10),
        "drift_comparator_holdout_mae_pp": float(sum(drift) / 10),
        "historical_gate": "PASS" if hits >= 8 else "FAIL",
        "future_accuracy": "NOT_COMPARED",
        "probability_guarantee": False,
    }
    if set(output) != set(expected):
        raise ValueError("Forecast result contract mismatch")
    for key, value in expected.items():
        actual = output[key]
        if type(actual) is not type(value) or (
            not math.isclose(value, actual, rel_tol=1e-12, abs_tol=1e-12) if type(value) is float else value != actual
        ):
            raise ValueError("Forecast arithmetic or qualification mismatch")
    return {"arithmetic": "LOCAL_RATIONAL_REPRODUCED", "historical_gate": expected["historical_gate"]}


def run(body, *, run_id):
    started = time.perf_counter()

    def acquire(task, inputs, deps):
        req = inputs["request"]
        if req["source_mode"] == "world_bank":
            return fetch_world_unemployment(req["historical_cutoff"])
        snapshot = req["snapshot"]
        return {
            "rows": snapshot["rows"],
            "source": {
                "origin": "CALLER_SUPPLIED_SNAPSHOT",
                "indicator": WORLD_UNEMPLOYMENT_INDICATOR,
                "geography": "WLD",
                "vintage_date": snapshot["vintage_date"],
                "source_url": snapshot["source_url"],
                "data_kind": "CALLER_LABELLED_ILO_MODELLED_ESTIMATES",
                "retrieved_at": None,
                "raw_sha256": None,
                "external_fact_verification": "NOT_ESTABLISHED",
            },
        }

    def validate(task, inputs, deps):
        return _history(deps["research"]["result"], inputs["cutoff"], inputs["target"])

    def predict(task, inputs, deps):
        rows = deps["validate_history"]["result"]["rows"]
        return {
            "forecast": forecast_annual_rate(
                [(f"{row['year']:04d}-01-01", row["value"]) for row in rows], inputs["target"]
            )
        }

    def verify(task, inputs, deps):
        return reproduce(
            deps["research"]["result"],
            deps["validate_history"]["result"],
            deps["predict"]["result"]["forecast"],
            inputs["target"],
            inputs["cutoff"],
        )

    def deliver(task, inputs, deps):
        checked = deps["verify"]["result"]
        history, forecast = deps["validate_history"]["result"], deps["predict"]["result"]["forecast"]
        qualification = (
            "HISTORICAL_GATE_FAILED" if checked["historical_gate"] == "FAIL" else "PROVISIONAL_HISTORICAL_ONLY"
        )
        report = {
            "schema": TEMPLATE,
            "run_id": run_id,
            "history": history,
            "forecast": forecast,
            "verification": checked,
            "qualification": qualification,
            "authority_engine_attestation": "NOT_ESTABLISHED",
            "accepted_operational_outcome": False,
            "action_authorized": False,
            "limitations": [
                "Unemployment is one indicator, not the whole job market.",
                "Persistence and descriptive residual band, not causal or calibrated probabilities.",
                "Single revised vintage, ten holdout targets; not real-time vintage validation.",
            ],
        }
        factory = ArtifactFactory(Path(os.getenv("ORQEVIA_DATA_DIR", "/data")) / "artifacts")
        artifact = factory.create(
            kind="json",
            content=json.dumps(report, sort_keys=True, allow_nan=False),
            task_id=run_id,
            creator=task.agent,
            provenance="Existing DAG forecast composition; local rational reproduction only",
        )
        metadata, raw = factory.retrieve(artifact["artifact_id"])
        if metadata != artifact or digest(report) != digest(json.loads(raw)):
            raise ValueError("Forecast artifact readback mismatch")
        return {"artifact": metadata, "validation": checked["historical_gate"], "qualification": qualification}

    graph = tasks()
    outcome = execute(
        graph,
        {"research": acquire, "validate_history": validate, "predict": predict, "verify": verify, "deliver": deliver},
        {"request": body.model_dump(mode="json"), "cutoff": body.historical_cutoff, "target": body.target_year},
        workers=1,
    )
    delivery = outcome["tasks"]["deliver"].get("result", {})
    stages = {
        step.id: {**{k: v for k, v in outcome["tasks"][step.id].items() if k != "result"}, "agent": step.agent}
        for step in graph
    }
    evidence = None
    if delivery:
        history, forecast = (
            outcome["tasks"]["validate_history"]["result"],
            outcome["tasks"]["predict"]["result"]["forecast"],
        )
        evidence = {
            key: forecast[key]
            for key in (
                "target_year",
                "historical_cutoff",
                "holdout_count",
                "holdout_coverage_count",
                "holdout_mae_pp",
                "drift_comparator_holdout_mae_pp",
            )
        }
        evidence.update(
            source_origin=history["source"]["origin"],
            snapshot_sha256=history["snapshot_sha256"],
            arithmetic="LOCAL_RATIONAL_REPRODUCED",
        )
    return {
        "workflow_run_id": run_id,
        "template": TEMPLATE,
        "status": outcome["status"],
        "validation": delivery.get("validation", "UNAVAILABLE"),
        "qualification": delivery.get("qualification", "UNAVAILABLE"),
        "authority_engine_attestation": "NOT_ESTABLISHED",
        "qualification_evidence": evidence,
        "artifacts": [delivery["artifact"]] if "artifact" in delivery else [],
        "tasks": stages,
        "metrics": {
            "model_calls": 0,
            "cost_usd": 0,
            "cost_scope": "EXTERNAL_MODEL_CALLS_ONLY",
            "elapsed_seconds": time.perf_counter() - started,
        },
        "limitations": ["Historical forecast only; no independent external Authority Engine attestation."],
    }
