import json
from app.portfolio_relay import PortfolioRelayPoller


class Response:
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return json.dumps(self.payload).encode()


class Fabric:
    def __init__(self): self.events = []
    def ingest(self, event): self.events.append(event); return {"accepted": True, "projected": True, "event_id": event["event_id"]}


def test_relay_claim_ingest_and_ack():
    requests = []
    event = {"event_id": "event-0001"}
    def opener(request, timeout):
        requests.append((request.method, request.full_url, request.data))
        return Response({"ok": True, "events": [event]} if request.method == "GET" else {"ok": True, "acknowledged": 1})
    fabric = Fabric()
    poller = PortfolioRelayPoller(fabric, url="https://portal.example/api/portfolio-relay", token="secret", interval_seconds=15, opener=opener)
    assert poller.pull_once() == {"claimed": 1, "ingested": 1, "acknowledged": 1}
    assert fabric.events == [event]
    assert requests[0][0] == "GET" and requests[1][0] == "POST"
    assert json.loads(requests[1][2]) == {"action": "ack", "event_ids": ["event-0001"]}


def test_disabled_relay_is_noop():
    assert PortfolioRelayPoller(Fabric(), url="", token="").pull_once() == {"claimed": 0, "ingested": 0, "acknowledged": 0}


import pytest

@pytest.mark.parametrize("count", [0, 1, 2])
def test_acknowledgement_reports_confirmed_count(count):
    def opener(request, timeout):
        return Response({"ok": True, "events": [{"event_id": "event-0001"}, {"event_id": "event-0002"}]} if request.method == "GET" else {"ok": True, "acknowledged": count})
    poller = PortfolioRelayPoller(Fabric(), url="https://portal.example/api/portfolio-relay", token="secret", opener=opener)
    assert poller.pull_once() == {"claimed": 2, "ingested": 2, "acknowledged": count}

@pytest.mark.parametrize("receipt", [{"ok": False, "acknowledged": 1}, {"ok": True}, {"ok": True, "acknowledged": True}, {"ok": True, "acknowledged": -1}, {"ok": True, "acknowledged": 2}, []])
def test_invalid_acknowledgement_fails_closed(receipt):
    def opener(request, timeout):
        return Response({"ok": True, "events": [{"event_id": "event-0001"}]} if request.method == "GET" else receipt)
    poller = PortfolioRelayPoller(Fabric(), url="https://portal.example/api/portfolio-relay", token="secret", opener=opener)
    with pytest.raises(ValueError, match="Invalid portfolio acknowledgement receipt"):
        poller.pull_once()

def test_mve001_real_fabric_relay(tmp_path):
    """Synthetic, in-process qualification: real relay and SQLite fabric, no live network."""
    from copy import deepcopy
    from app.event_fabric import EventFabric

    fabric = EventFabric(str(tmp_path / "mve001-events.db"))
    base = {
        "schema_version": "1.0.0",
        "event_id": "mve001-velyqua-fixture",
        "event_type": "velyqua.observation.recorded",
        "source": "velyqua",
        "occurred_at": "2026-12-06T00:00:00Z",
        "correlation_id": "MVE-001-SYNTHETIC",
        "subject_id": None,
        "evidence_level": "E1",
        "provenance": ["synthetic-fixture:no-physical-observation"],
        "payload": {"synthetic": True, "observation_available": False},
    }
    portal = {**base, "event_id": "mve001-portal-fixture",
              "source": "the-portal", "event_type": "portal.experiment.completed"}
    current = {**base, "event_id": "mve001-orqevia-fixture",
               "source": "orqevia", "event_type": "orqevia.review.completed"}
    legacy = {**base, "event_id": "mve001-legacy-fixture", "source": "prime"}
    missing = {**base, "event_id": "mve001-missing-provenance"}
    del missing["provenance"]
    collision = deepcopy(base)
    collision["payload"]["observation_available"] = True
    queue = [base, portal, current, legacy, missing, collision]
    ack_batches = []

    def opener(request, timeout):
        assert request.get_header("Authorization") == "Bearer synthetic-test-only"
        if request.method == "GET":
            return Response({"ok": True, "events": queue})
        body = json.loads(request.data)
        assert body["action"] == "ack"
        ack_batches.append(body["event_ids"])
        return Response({"ok": True, "acknowledged": len(body["event_ids"])})

    poller = PortfolioRelayPoller(
        fabric, url="https://portal.example/api/portfolio-relay",
        token="synthetic-test-only", opener=opener,
    )
    expected = [base["event_id"], portal["event_id"], current["event_id"]]
    assert poller.pull_once() == {"claimed": 6, "ingested": 3, "acknowledged": 3}
    assert poller.pull_once() == {"claimed": 6, "ingested": 3, "acknowledged": 3}
    assert ack_batches == [expected, expected]
    rows = fabric.recent()
    assert {row["event_id"] for row in rows} == set(expected)
    assert all(row["evidence_level"] == "E1" for row in rows)
    assert all(row["payload"]["synthetic"] is True for row in rows)
    assert all(row["payload"]["observation_available"] is False for row in rows)
    with fabric.connect() as db:
        assert db.execute("SELECT count(*) FROM event_projections").fetchone()[0] == 12
        assert db.execute(
            "SELECT count(*) FROM event_projections WHERE status='projected'"
        ).fetchone()[0] == 12
        assert db.execute(
            "SELECT count(*) FROM cognitive_review_queue WHERE status='pending'"
        ).fetchone()[0] == 0
    with fabric.memory.connect() as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 3


def test_relay_withholds_ack_until_projection_success():
    requests = []
    event = {"event_id": "event-0001"}

    class PartialFabric:
        projected = False

        def ingest(self, _event):
            return {"accepted": True, "projected": self.projected, "event_id": _event["event_id"]}

    def opener(request, timeout):
        requests.append(request.method)
        return Response({"ok": True, "events": [event]} if request.method == "GET" else {"ok": True, "acknowledged": 1})

    fabric = PartialFabric()
    poller = PortfolioRelayPoller(fabric, url="https://portal.example/api/portfolio-relay", token="synthetic", opener=opener)
    assert poller.pull_once() == {"claimed": 1, "ingested": 0, "acknowledged": 0}
    assert requests == ["GET"]
    fabric.projected = True
    assert poller.pull_once() == {"claimed": 1, "ingested": 1, "acknowledged": 1}
    assert requests == ["GET", "GET", "POST"]


@pytest.mark.parametrize("identity", [None, "event-other", 1])
def test_relay_rejects_mismatched_ingest_receipt(identity):
    calls = []

    class WrongReceipt:
        def ingest(self, event):
            return {"accepted": True, "projected": True, "event_id": identity}

    def opener(request, timeout):
        calls.append(request.method)
        return Response({"ok": True, "events": [{"event_id": "event-0001"}]})

    poller = PortfolioRelayPoller(
        WrongReceipt(), url="https://portal.example/api/portfolio-relay",
        token="synthetic", opener=opener,
    )
    assert poller.pull_once() == {"claimed": 1, "ingested": 0, "acknowledged": 0}
    assert calls == ["GET"]


def test_relay_deduplicates_acknowledgement_batch():
    event = {"event_id": "event-0001"}

    def opener(request, timeout):
        if request.method == "GET":
            return Response({"ok": True, "events": [event, event]})
        assert json.loads(request.data) == {"action": "ack", "event_ids": [event["event_id"]]}
        return Response({"ok": True, "acknowledged": 1})

    poller = PortfolioRelayPoller(
        Fabric(), url="https://portal.example/api/portfolio-relay",
        token="synthetic", opener=opener,
    )
    assert poller.pull_once() == {"claimed": 2, "ingested": 1, "acknowledged": 1}


@pytest.mark.parametrize("url", [
    "http://portal.example/api/portfolio-relay",
    "ftp://portal.example/relay",
    "https:///relay",
    "https://user:password@portal.example/relay",
    "https://portal.example/relay?untrusted=1",
    "https://portal.example/relay#fragment",
])
def test_relay_rejects_unsafe_configured_endpoint(url):
    def opener(*args, **kwargs):
        pytest.fail("Unsafe endpoint must not reach transport")
    poller = PortfolioRelayPoller(Fabric(), url=url, token="synthetic", opener=opener)
    with pytest.raises(ValueError, match="fixed HTTPS endpoint"):
        poller.pull_once()


def test_relay_bearer_is_not_forwardable():
    def opener(request, timeout):
        assert request.get_header("Authorization") == "Bearer synthetic"
        assert "Authorization" not in request.headers
        assert request.unredirected_hdrs["Authorization"] == "Bearer synthetic"
        return Response({"ok": True, "events": []})
    poller = PortfolioRelayPoller(
        Fabric(), url="https://portal.example/relay", token="synthetic", opener=opener,
    )
    assert poller.pull_once() == {"claimed": 0, "ingested": 0, "acknowledged": 0}


def test_default_relay_transport_refuses_redirects(monkeypatch):
    import urllib.request
    from app.portfolio_relay import _NoRedirect

    captured = []

    class Opener:
        def open(self, request, timeout):
            return Response({"ok": True, "events": []})

    def build(*handlers):
        captured.extend(handlers)
        return Opener()

    monkeypatch.setattr(urllib.request, "build_opener", build)
    poller = PortfolioRelayPoller(Fabric(), url="https://portal.example/relay", token="synthetic")
    assert len(captured) == 1 and isinstance(captured[0], _NoRedirect)
    for destination in ("https://other.example/relay", "http://portal.example/relay", "https://portal.example/new"):
        assert captured[0].redirect_request(None, None, 302, "Found", {}, destination) is None
    assert poller.pull_once() == {"claimed": 0, "ingested": 0, "acknowledged": 0}


def test_runtime_relay_rejects_missing_and_shared_credentials(monkeypatch):
    from app import portfolio_relay

    monkeypatch.setenv("PORTFOLIO_RELAY_URL", "https://portal.example/relay")
    monkeypatch.setenv("PORTFOLIO_RELAY_TOKEN", "fixture-shared")
    monkeypatch.delenv("PORTFOLIO_RELAY_CONSUMER_TOKEN", raising=False)
    monkeypatch.setattr(portfolio_relay, "PortfolioRelayPoller", lambda *a, **kw: pytest.fail("unexpected relay"))
    assert portfolio_relay.start_configured_relay() is None
    monkeypatch.setenv("PORTFOLIO_RELAY_CONSUMER_TOKEN", "fixture-shared")
    assert portfolio_relay.start_configured_relay() is None


def test_runtime_relay_uses_scoped_credentials_and_canonical_store(monkeypatch):
    from threading import Event
    from app import portfolio_relay, runtime

    fabric = Fabric()
    monkeypatch.setitem(runtime._services, "events", fabric)
    token = "fixture-consumer-credential-distinct"
    url = "https://portal.example/relay"
    monkeypatch.setenv("PORTFOLIO_RELAY_URL", url)
    monkeypatch.setenv("PORTFOLIO_RELAY_TOKEN", "fixture-shared")
    monkeypatch.setenv("PORTFOLIO_RELAY_CONSUMER_TOKEN", token)
    called = Event()
    seen = []

    def opener(request, timeout):
        seen.append((request.method, request.get_header("Authorization")))
        called.set()
        return Response({"ok": True, "events": []})

    def factory(store, **kwargs):
        assert store is fabric
        assert kwargs == {"url": url, "token": token}
        return PortfolioRelayPoller(store, opener=opener, **kwargs)

    monkeypatch.setattr(portfolio_relay, "PortfolioRelayPoller", factory)
    relay = portfolio_relay.start_configured_relay()
    assert relay is not None
    try:
        assert called.wait(timeout=5)
    finally:
        relay.stop()
    assert not relay._thread.is_alive()
    assert seen == [("GET", "Bearer " + token)]


@pytest.mark.parametrize("receipt", [
    [], {}, {"events": []}, {"ok": False, "events": [{"event_id": "untrusted"}]},
    {"ok": True, "reason": "storage unavailable", "events": []},
    {"ok": True, "events": {}}, {"ok": "true", "events": []},
    {"ok": True, "events": [{"event_id": "one"}, {"event_id": "two"}]},
])
def test_invalid_claim_receipt_never_ingests_or_acknowledges(receipt):
    calls = []
    fabric = Fabric()

    def opener(request, timeout):
        calls.append(request.method)
        return Response(receipt)

    poller = PortfolioRelayPoller(fabric, url="https://portal.example/relay", token="synthetic", opener=opener)
    with pytest.raises(ValueError, match="Invalid portfolio claim receipt"):
        poller.pull_once(limit=1)
    assert calls == ["GET"]
    assert fabric.events == []


_CLAIM = {"event_id": "event-0001", "claim_token": "c5fcdb1a-49d0-46dd-88b3-2d4ce93d06ee"}


def test_fenced_relay_acknowledges_only_current_claim_after_projection():
    from urllib.parse import parse_qs, urlsplit

    events = [{"event_id": "event-0001"}, {"event_id": "event-0002"}]
    claims = [_CLAIM, {**_CLAIM, "event_id": "event-0002"}]
    bodies = []

    class PartialFabric:
        def ingest(self, event):
            return {"accepted": True, "projected": event == events[0], "event_id": event["event_id"]}

    def opener(request, timeout):
        if request.method == "GET":
            assert parse_qs(urlsplit(request.full_url).query)["claim_protocol"] == ["2"]
            return Response({"ok": True, "claim_protocol": 2, "events": events, "claims": claims})
        bodies.append(json.loads(request.data))
        return Response({"ok": True, "acknowledged": 1})

    poller = PortfolioRelayPoller(
        PartialFabric(), url="https://portal.example/relay", token="synthetic",
        opener=opener, claim_protocol="2",
    )
    assert poller.pull_once() == {"claimed": 2, "ingested": 1, "acknowledged": 1}
    assert bodies == [{"action": "ack", "claim_protocol": 2, "claims": [_CLAIM]}]


@pytest.mark.parametrize("overrides", [
    {"claim_protocol": 1}, {"claim_protocol": "2"}, {"claims": None}, {"claims": []},
    {"claims": [{**_CLAIM, "event_id": "wrong"}]},
    {"claims": [{**_CLAIM, "claim_token": "invalid"}]},
    {"claims": [{**_CLAIM, "claim_token": _CLAIM["claim_token"].upper()}]},
    {"claims": [{**_CLAIM, "extra": True}]},
    {"events": [{"event_id": "event-0001"}] * 2, "claims": [_CLAIM] * 2},
])
def test_fenced_relay_rejects_invalid_binding_before_ingest(overrides):
    calls = []
    fabric = Fabric()

    def opener(request, timeout):
        calls.append(request.method)
        return Response({"ok": True, "claim_protocol": 2, "events": [{"event_id": "event-0001"}], "claims": [_CLAIM], **overrides})

    poller = PortfolioRelayPoller(fabric, url="https://portal.example/relay", token="synthetic", opener=opener, claim_protocol="2")
    with pytest.raises(ValueError, match="Invalid portfolio claim binding"):
        poller.pull_once()
    assert fabric.events == []
    assert calls == ["GET"]


def test_legacy_consumer_refuses_fenced_response():
    fabric = Fabric()

    def opener(request, timeout):
        assert request.method == "GET"
        return Response({"ok": True, "claim_protocol": 2, "events": [{"event_id": "event-0001"}], "claims": [_CLAIM]})

    with pytest.raises(ValueError, match="Unexpected portfolio claim protocol"):
        PortfolioRelayPoller(fabric, url="https://portal.example/relay", token="synthetic", opener=opener, claim_protocol="1").pull_once()
    assert fabric.events == []
