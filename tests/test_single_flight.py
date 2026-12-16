"""Offline contract tests; no provider, model invocation or production admission."""

import pytest

from app.job_queue import JobQueue, QueuePolicy
from app.single_flight import SingleFlightQueue


def submit(flight, consumer="first", **overrides):
    args = {
        "request": {"agent": "a02", "model": "fixture", "prompt": "synthetic"},
        "scope": "owner-fixture",
        "work_key": "work",
        "consumer_key": consumer,
        "model_digest": "sha256:" + "a" * 64,
        "prompt_version": "v1",
        "options": {"temperature": 0},
        "freshness_seconds": 60,
    }
    args.update(overrides)
    return flight.submit(**args)


@pytest.fixture
def flight(tmp_path):
    return SingleFlightQueue(JobQueue(tmp_path / "queue.db", QueuePolicy()), clock=lambda: 100)


def test_equivalent_consumers_share_one_queued_source(flight):
    a = submit(flight)
    b = submit(flight, "second")
    assert a["source_job_id"] == b["source_job_id"]
    assert a["consumer_id"] != b["consumer_id"]
    assert submit(flight) == a
    with flight.queue.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 1
    assert flight.metrics()["eligible_duplicate_calls_avoided"] == 0


def test_scope_independence_and_cancellation_are_distinct(flight):
    a = submit(flight)
    b = submit(flight, "second")
    isolated = submit(flight, "third", scope="another-owner")
    independent = submit(flight, "fourth", independent=True)
    assert len({a["source_job_id"], isolated["source_job_id"], independent["source_job_id"]}) == 3
    with pytest.raises(KeyError):
        flight.get(a["consumer_id"], scope="another-owner")
    with pytest.raises(KeyError):
        flight.cancel(a["consumer_id"], scope="another-owner")
    assert flight.cancel(a["consumer_id"], scope="owner-fixture")["status"] == "cancelled"
    assert flight.get(b["consumer_id"], scope="owner-fixture")["status"] == "queued"
    assert flight.cancel(b["consumer_id"], scope="owner-fixture")["status"] == "cancelled"
    assert flight.queue.get(a["source_job_id"])["status"] == "cancelled"


@pytest.mark.parametrize("patch", [
    {"allow_cloud": True},
    {"allow_cloud": 0},
    {"external_execution": True},
    {"response_schema_order": "declared"},
    {"reservation_seconds": 30},
    {"before_admission": None},
    {"prompt": " "},
])
def test_unsupported_request_rejected_before_reservation(flight, patch):
    request = {"agent": "a02", "model": "fixture", "prompt": "synthetic", **patch}
    with pytest.raises(ValueError):
        submit(flight, request=request)
    assert flight.metrics()["accepted_consumers"] == 0


@pytest.mark.parametrize("options", [None, [], "temperature"])
def test_invalid_options_rejected_before_reservation(flight, options):
    with pytest.raises(ValueError, match="Actual inference options required"):
        submit(flight, options=options)
    assert flight.metrics()["accepted_consumers"] == 0


@pytest.mark.parametrize("now", [float("nan"), float("inf"), True, 10**400])
def test_invalid_clock_rejected_before_reservation(flight, now):
    flight.clock = lambda: now
    with pytest.raises(ValueError, match="Finite flight clock required"):
        submit(flight)
    assert flight.metrics()["accepted_consumers"] == 0


def test_cancelled_pending_flight_cannot_absorb_new_consumer(flight, monkeypatch):
    monkeypatch.setattr(flight, "_ensure_source", lambda _: None)
    a = submit(flight)
    flight.cancel(a["consumer_id"], scope="owner-fixture")
    b = submit(flight, "second")
    assert a["consumer_id"] != b["consumer_id"]
    assert flight.metrics()["physical_flights"] == 2


def test_rejected_source_drops_pending_payload(flight, monkeypatch):
    def reject(**kwargs):
        raise ValueError("invalid fixture")

    monkeypatch.setattr(flight.queue, "submit", reject)
    with pytest.raises(ValueError, match="invalid fixture"):
        submit(flight)
    with flight.queue.connect() as db:
        row = db.execute("SELECT state,request_json FROM compute_single_flights").fetchone()
        assert row["state"] == "FAILED"
        assert row["request_json"] is None
