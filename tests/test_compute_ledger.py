from app.compute_ledger import ComputeLedger


def test_summary_and_scorecard_rank_measured_routes(tmp_path):
    ledger = ComputeLedger(str(tmp_path / "compute.db"))
    ledger.record(task_id="a", stage="answer", provider="ollama", model="gemma3:1b", latency_ms=1000, success=True, output_units=30, metadata={"output_tokens_per_second": 30.0})
    ledger.record(task_id="b", stage="answer", provider="ollama", model="gemma3:1b", latency_ms=1200, success=True, output_units=28, metadata={"output_tokens_per_second": 28.0})
    ledger.record(task_id="c", stage="verify", provider="ollama", model="slow", latency_ms=3000, success=False, metadata={"output_tokens_per_second": 5.0})

    summary = ledger.summary()
    fast = next(group for group in summary["groups"] if group["model"] == "gemma3:1b")
    assert fast["calls"] == 2
    assert fast["failed_calls"] == 0
    assert fast["p95_latency_ms"] == 1200.0
    assert fast["stages"] == ["answer"]

    scorecard = ledger.scorecard()
    assert scorecard["selection_mode"] == "evidence_only"
    assert scorecard["ranking"][0]["model"] == "gemma3:1b"
    assert scorecard["ranking"][-1]["failed_calls"] == 1


def test_deterministic_and_unknown_events_do_not_enter_model_ranking(tmp_path):
    ledger = ComputeLedger(str(tmp_path / "compute.db"))
    ledger.record(task_id="a", stage="deterministic", provider="sqlite", model="none", latency_ms=1, success=True)
    ledger.record(task_id="a", stage="deterministic", provider="python", model="none", latency_ms=2, success=True)
    ledger.record(task_id="b", stage="answer", provider="ollama", model="local", latency_ms=1000, success=True, output_units=10, metadata={"output_tokens_per_second": 10})
    ledger.record(task_id="b", stage="answer", provider="frontier", model="remote", latency_ms=2000, success=False, estimated_cost_usd=0.01, metadata={"output_tokens_per_second": 999})
    ledger.record(task_id="c", stage="other", provider="unknown", model="x", latency_ms=1, success=True)
    result = ledger.report(5)
    assert result["summary"]["execution_counts"] == {"deterministic": 2, "model": 2, "unclassified": 1}
    assert result["summary"]["distinct_task_count"] == 3
    assert result["summary"]["unknown_cost_event_count"] == 4
    assert result["summary"]["known_estimated_cost_usd"] == 0.01
    assert {group["provider"] for group in result["scorecard"]["ranking"]} == {"ollama", "frontier"}
    assert next(group for group in result["summary"]["groups"] if group["provider"] == "frontier")["average_output_tokens_per_second"] is None


def test_report_reads_single_consistent_bounded_snapshot(tmp_path, monkeypatch):
    ledger = ComputeLedger(str(tmp_path / "compute.db"))
    for i in range(4):
        ledger.record(task_id=str(i), stage="answer", provider="ollama", model="local", latency_ms=1, success=True)
    original = ledger.recent
    reads = []
    def recent(limit):
        reads.append(limit)
        return original(limit)
    monkeypatch.setattr(ledger, "recent", recent)
    report = ledger.report(2)
    assert reads == [2]
    assert len(report["events"]) == report["summary"]["window"] == report["scorecard"]["window"] == 2
    assert report["summary"]["known_estimated_cost_usd"] is None


def test_invalid_throughput_not_used_for_model_ranking(tmp_path):
    ledger = ComputeLedger(str(tmp_path / "compute.db"))
    for value in (True, -1, float("nan"), float("inf"), "12", 12):
        ledger.record(task_id="a", stage="answer", provider="ollama", model="local", latency_ms=1, success=True, metadata={"output_tokens_per_second": value})
    assert ledger.summary()["groups"][0]["average_output_tokens_per_second"] == 12


def test_usage_counters_reject_non_integer_negative_or_unrepresentable_values(tmp_path):
    ledger = ComputeLedger(str(tmp_path / "compute.db"))
    args = dict(task_id="a", stage="answer", provider="ollama", model="local",
                latency_ms=1, success=True)
    for bad in (True, -1, "5", 2.5, 10**400, float("nan"), None):
        row = ledger.record(**args, input_units=bad, output_units=bad)
        assert row["input_units"] is None and row["output_units"] is None
    ledger.record(**args, input_units=7, output_units=0)
    group = ledger.summary()["groups"][0]
    assert group["input_units"] == 7
    assert group["output_units"] == 0
    assert group["unknown_input_units_event_count"] == 7
    assert group["unknown_output_units_event_count"] == 7


def test_corrupt_historical_usage_counts_do_not_break_accounting(tmp_path):
    import sqlite3

    ledger = ComputeLedger(str(tmp_path / "compute.db"))
    args = dict(task_id="a", stage="answer", provider="ollama", model="local",
                latency_ms=1, success=True)
    ledger.record(**args, input_units=7, output_units=0)
    row = ledger.record(**args, input_units=9, output_units=9)
    with sqlite3.connect(ledger.path) as db:
        db.execute("UPDATE compute_events SET input_units=?, output_units=? WHERE event_id=?",
                   ("unknown", -9, row["event_id"]))
    report = ledger.report()
    group = report["summary"]["groups"][0]
    assert group["input_units"] == 7 and group["output_units"] == 0
    assert group["unknown_input_units_event_count"] == 1
    assert group["unknown_output_units_event_count"] == 1
    assert report["summary"]["usage_accounting_scope"] == "known_unit_subtotals_with_separate_unknown_event_counts"
    assert report["scorecard"]["ranking"][0]["unknown_input_units_event_count"] == 1


def test_invalid_cost_has_same_unknown_value_before_and_after_persistence(tmp_path):
    ledger = ComputeLedger(str(tmp_path / "compute.db"))
    args = dict(task_id="a", stage="answer", provider="ollama", model="local",
                latency_ms=1, success=True)
    for bad in (True, -1, "0.25", 10**400, float("nan"), float("inf"), None):
        row = ledger.record(**args, estimated_cost_usd=bad)
        assert row["estimated_cost_usd"] is None
    ledger.record(**args, estimated_cost_usd=0)
    report = ledger.report()
    assert report["summary"]["known_estimated_cost_usd"] == 0
    assert report["summary"]["unknown_cost_event_count"] == 7
    assert not report["summary"]["known_estimated_cost_overflow"]
    assert sum(row["estimated_cost_usd"] is None for row in report["events"]) == 7


def test_finite_measurements_do_not_emit_nonfinite_aggregates(tmp_path):
    import json
    ledger = ComputeLedger(str(tmp_path / "compute.db"))
    args = dict(task_id="a", stage="answer", provider="ollama", model="local",
                latency_ms=1, success=True, estimated_cost_usd=1e308,
                metadata={"output_tokens_per_second": 1e308})
    ledger.record(**args)
    ledger.record(**args)
    report = ledger.report()
    assert report["summary"]["known_estimated_cost_usd"] is None
    assert report["summary"]["known_estimated_cost_overflow"]
    assert report["summary"]["unknown_cost_event_count"] == 0
    assert report["summary"]["groups"][0]["average_output_tokens_per_second"] == 1e308
    json.dumps(report, allow_nan=False)


def test_inference_measurements_reject_coercion_and_preserve_unknown():
    from app.compute_ledger import measured_units, measured_seconds, tokens_per_second

    for value in (None, True, False, "3", 3.0, 3.9, -1, float("inf"), float("nan"), 2**63, 10**400):
        assert measured_units(value) is None
        assert measured_seconds(value) is None
        assert tokens_per_second(value, 1_000_000_000) is None
        assert tokens_per_second(3, value) is None
    assert measured_units(0) == 0
    assert measured_seconds(0) == 0
    assert tokens_per_second(0, 1_000_000_000) == 0
    assert tokens_per_second(3, 0) is None
    assert tokens_per_second(3, 2_000_000_000) == 1.5
    assert tokens_per_second(1, 3_000_000_000) == 0.333
    assert tokens_per_second(2**63 - 1, 1) > 0
