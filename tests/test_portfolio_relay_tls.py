"""Real loopback TLS relay qualification with synthetic events and SQLite."""

import json
import ssl
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography.hazmat.primitives import serialization

from app.event_fabric import EventFabric
from app.portfolio_relay import PortfolioRelayPoller
from scripts.repair_lan_tls import reissue
from tests.test_lan_tls_repair import old_certificates


def test_relay_https_trust_authentication_and_recovery(tmp_path, monkeypatch):
    ca, ca_key, old_leaf, key = old_certificates()
    ca, leaf = reissue(ca, ca_key, old_leaf, key)
    (tmp_path / "ca.crt").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "server.crt").write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "server.key").write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    fixture = {
        "schema_version": "1.0.0",
        "event_id": "synthetic-tls-relay-fixture",
        "event_type": "portal.experiment.completed",
        "source": "the-portal",
        "occurred_at": "2026-12-12T00:00:00Z",
        "correlation_id": "synthetic-tls-relay",
        "subject_id": None,
        "evidence_level": "E1",
        "provenance": ["synthetic:tls-relay"],
        "payload": {"synthetic": True},
    }
    token = "synthetic-loopback-fixture-only"
    requests = []
    acknowledgements = []
    fabric = EventFabric(str(tmp_path / "events.db"))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def permitted(self):
            if self.headers.get("Authorization") != "Bearer " + token:
                self.reply(401, {"error": "unauthorized"})
                return False
            requests.append(self.command)
            return True

        def do_GET(self):
            if self.permitted():
                self.reply(200, {"ok": True, "events": [fixture, fixture]})

        def do_POST(self):
            if self.permitted():
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                acknowledgements.append(body)
                self.reply(200, {"ok": True, "acknowledged": len(body["event_ids"])})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.minimum_version = ssl.TLSVersion.TLSv1_2
    server_tls.load_cert_chain(tmp_path / "server.crt", tmp_path / "server.key")
    server.socket = server_tls.wrap_socket(server.socket, server_side=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        url = f"https://127.0.0.1:{server.server_port}/api/portfolio-relay"

        def opener(context):
            return urllib.request.build_opener(
                urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context)
            ).open

        trusted = ssl.create_default_context(cafile=str(tmp_path / "ca.crt"))
        untrusted = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with pytest.raises(urllib.error.URLError) as error:
            PortfolioRelayPoller(fabric, url=url, token=token, opener=opener(untrusted)).pull_once()
        assert isinstance(error.value.reason, ssl.SSLCertVerificationError)
        with pytest.raises(urllib.error.HTTPError) as error:
            PortfolioRelayPoller(fabric, url=url, token="wrong-fixture", opener=opener(trusted)).pull_once()
        assert error.value.code == 401
        assert requests == []
        assert fabric.recent() == []

        poller = PortfolioRelayPoller(fabric, url=url, token=token, opener=opener(trusted))
        original = fabric._memory

        def interrupted(event):
            original(event)
            raise RuntimeError("synthetic interruption after memory commit")

        monkeypatch.setattr(fabric, "_memory", interrupted)
        assert poller.pull_once() == {"claimed": 2, "ingested": 0, "acknowledged": 0}
        assert acknowledgements == []
        monkeypatch.setattr(fabric, "_memory", original)
        assert poller.pull_once() == {"claimed": 2, "ingested": 1, "acknowledged": 1}
        assert poller.pull_once() == {"claimed": 2, "ingested": 1, "acknowledged": 1}
        assert requests == ["GET", "GET", "POST", "GET", "POST"]
        assert acknowledgements == [{"action": "ack", "event_ids": [fixture["event_id"]]}] * 2
        assert len(fabric.recent()) == 1
        assert len(fabric.memory.recent_episodes()) == 1
        with fabric.connect() as db:
            assert db.execute("SELECT count(*) FROM event_projections WHERE status='projected'").fetchone()[0] == 4
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
    assert not worker.is_alive()
