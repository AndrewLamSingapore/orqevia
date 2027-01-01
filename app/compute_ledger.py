"""Durable, local compute accounting for ORQEVIA reasoning calls."""
from __future__ import annotations

import json
import math
import os
import sqlite3
from statistics import mean
from contextlib import closing
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _percentile(values: list[float], percentile: float) -> float | None:
    """Nearest-rank percentile for small, durable telemetry windows."""
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    rank = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * percentile) - 1))
    return round(ordered[rank], 3)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def measured_units(value: Any) -> int | None:
    """A measured count is an exact nonnegative SQLite integer or unknown."""
    if type(value) is int and 0 <= value <= 2**63 - 1:
        return value
    return None


def measured_seconds(duration_ns: Any) -> float | None:
    """Convert exact provider nanoseconds to seconds without inventing measurements."""
    duration = measured_units(duration_ns)
    return duration / 1_000_000_000 if duration is not None else None


def tokens_per_second(tokens: Any, duration_ns: Any) -> float | None:
    """One rate contract for blocking, streamed and recorded inference."""
    count, seconds = measured_units(tokens), measured_seconds(duration_ns)
    return round(count / seconds, 3) if count is not None and seconds else None


class ComputeLedger:
    def __init__(self, path: str | None = None):
        data_dir = os.getenv("ORQEVIA_DATA_DIR", "/data").strip() or "/data"
        self.path = path or os.getenv("ORQEVIA_COMPUTE_DB") or str(Path(data_dir) / "compute-ledger.db")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                create table if not exists compute_events (
                    event_id text primary key, task_id text not null, stage text not null,
                    provider text not null, model text not null, latency_ms integer not null,
                    input_units integer, output_units integer, estimated_cost_usd real,
                    success integer not null, confidence text, verification text,
                    metadata_json text not null, created_at text not null
                )
            """)
            db.execute("create index if not exists compute_task_idx on compute_events(task_id, created_at)")

    def record(self, *, task_id: str, stage: str, provider: str, model: str,
               latency_ms: int, success: bool, input_units: int | None = None,
               output_units: int | None = None, estimated_cost_usd: float | None = None,
               confidence: str | None = None, verification: str | None = None,
               metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        event = {
            "event_id": str(uuid.uuid4()), "task_id": task_id, "stage": stage,
            "provider": provider, "model": model, "latency_ms": max(0, int(latency_ms)),
            "input_units": measured_units(input_units), "output_units": measured_units(output_units),
            "estimated_cost_usd": (float(estimated_cost_usd)
                                       if self._valid_measurement(estimated_cost_usd) else None),
            "success": 1 if success else 0,
            "confidence": confidence, "verification": verification,
            "metadata_json": json.dumps(metadata or {}, sort_keys=True), "created_at": _now(),
        }
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""insert into compute_events(event_id,task_id,stage,provider,model,latency_ms,input_units,output_units,estimated_cost_usd,success,confidence,verification,metadata_json,created_at)
                        values(:event_id,:task_id,:stage,:provider,:model,:latency_ms,:input_units,:output_units,:estimated_cost_usd,:success,:confidence,:verification,:metadata_json,:created_at)""", event)
        return {**event, "success": bool(event["success"]), "metadata": metadata or {}}

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            rows = db.execute("select * from compute_events order by created_at desc limit ?", (max(1, min(limit, 500)),)).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["success"] = bool(item["success"])
            if not self._valid_measurement(item["estimated_cost_usd"]):
                item["estimated_cost_usd"] = None
            item["metadata"] = json.loads(item.pop("metadata_json"))
            out.append(item)
        return out

    def summary(self, limit: int = 500) -> dict[str, Any]:
        return self._summarize(self.recent(limit))

    @staticmethod
    def _execution_class(event: dict[str, Any]) -> str:
        if event["stage"] == "deterministic" and event["provider"] in {"python", "sqlite"} and event["model"] == "none":
            return "deterministic"
        if event["provider"] in {"ollama", "frontier"}:
            return "model"
        return "unclassified"

    @staticmethod
    def _valid_measurement(value: Any) -> bool:
        if type(value) not in (int, float):
            return False
        try:
            return math.isfinite(value) and value >= 0
        except OverflowError:
            return False

    @classmethod
    def _summarize(cls, events: list[dict[str, Any]]) -> dict[str, Any]:
        groups: dict[tuple[str, str, str], dict[str, Any]] = {}
        counts = {"deterministic": 0, "model": 0, "unclassified": 0}
        tasks = set()
        known_costs = []
        unknown_cost_count = 0
        for event in events:
            execution_class = cls._execution_class(event)
            counts[execution_class] += 1
            tasks.add(event["task_id"])
            cost = event["estimated_cost_usd"]
            if cls._valid_measurement(cost):
                known_costs.append(float(cost))
            else:
                unknown_cost_count += 1
            key = (event["provider"], event["model"], execution_class)
            group = groups.setdefault(key, {
                "provider": event["provider"], "model": event["model"], "execution_class": execution_class, "calls": 0,
                "successful_calls": 0, "latency_ms": 0, "input_units": 0,
                "output_units": 0, "unknown_input_units_event_count": 0,
                "unknown_output_units_event_count": 0, "output_tokens_per_second_samples": [],
                "latency_samples": [], "stages": set(), "last_seen_at": "",
            })
            group["calls"] += 1
            group["successful_calls"] += int(event["success"])
            group["latency_ms"] += int(event["latency_ms"] or 0)
            group["latency_samples"].append(float(event["latency_ms"] or 0))
            group["stages"].add(event["stage"])
            group["last_seen_at"] = max(group["last_seen_at"], event["created_at"])
            # Historical SQLite rows predate the exact counter contract. Do
            # not coerce malformed values, crash reports, or present unknown
            # counts as measured zero. Keep the legacy totals as known subtotals.
            for key in ("input_units", "output_units"):
                units = measured_units(event[key])
                if units is None:
                    group[f"unknown_{key}_event_count"] += 1
                else:
                    group[key] += units
            rate = event.get("metadata", {}).get("output_tokens_per_second")
            if execution_class == "model" and event["success"] and cls._valid_measurement(rate):
                group["output_tokens_per_second_samples"].append(float(rate))
        output = []
        for group in groups.values():
            calls = group["calls"]
            samples = group.pop("output_tokens_per_second_samples")
            latency_samples = group.pop("latency_samples")
            group["stages"] = sorted(group["stages"])
            group["failed_calls"] = calls - group["successful_calls"]
            group["success_rate"] = round(group["successful_calls"] / calls, 4)
            group["average_latency_ms"] = round(group.pop("latency_ms") / calls, 2)
            group["p95_latency_ms"] = _percentile(latency_samples, 0.95)
            group["average_output_tokens_per_second"] = round(mean(samples), 3) if samples else None
            output.append(group)
        output.sort(key=lambda item: (item["provider"], item["model"]))
        cost_overflow = False
        try:
            cost_subtotal = round(math.fsum(known_costs), 8) if known_costs else None
        except OverflowError:
            # Finite observations can still overflow their aggregate. Do not
            # emit Infinity or pretend the unavailable subtotal is zero.
            cost_subtotal = None
            cost_overflow = True
        return {"window": len(events), "groups": output,
                "execution_counts": counts, "distinct_task_count": len(tasks),
                "known_estimated_cost_usd": cost_subtotal,
                "known_estimated_cost_overflow": cost_overflow,
                "unknown_cost_event_count": unknown_cost_count,
                "accounting_scope": "bounded_ledger_events_not_total_system_compute",
                "usage_accounting_scope": "known_unit_subtotals_with_separate_unknown_event_counts"}

    def scorecard(self, limit: int = 500) -> dict[str, Any]:
        """Rank measured model routes without granting execution authority."""
        return self._rank(self.summary(limit))

    @staticmethod
    def _rank(summary: dict[str, Any]) -> dict[str, Any]:
        ranked = []
        for group in summary["groups"]:
            if group["execution_class"] != "model":
                continue
            throughput = group.get("average_output_tokens_per_second") or 0.0
            latency = group.get("average_latency_ms") or 0.0
            reliability = group.get("success_rate") or 0.0
            measured_score = round((reliability * 100.0) + min(throughput, 100.0) - min(latency / 1000.0, 60.0), 3)
            ranked.append({**group, "measured_score": measured_score})
        ranked.sort(key=lambda item: (-item["measured_score"], item["provider"], item["model"]))
        return {
            "window": summary["window"],
            "ranking": ranked,
            "selection_mode": "evidence_only",
            "ranking_scope": "observed_model_calls_only_not_capability_qualification",
            "authority": "routing policy remains deterministic and approval-gated",
        }

    def report(self, limit: int = 100) -> dict[str, Any]:
        """Derive all views from one bounded SQLite read, without extra inference."""
        events = self.recent(limit)
        summary = self._summarize(events)
        return {"events": events, "summary": summary, "scorecard": self._rank(summary)}
