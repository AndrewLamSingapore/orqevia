import hashlib
import json
import urllib.request

import pytest

from app.agent_registry import registered_agent_ids
from app.notebook_certification_transport import NoRedirect, credential_preflight, local_base, local_open


def fixture_config():
    tokens = {
        agent: "synthetic-notebook-preflight-credential-" + agent
        for agent in registered_agent_ids(include_orchestrator=False)
    }
    return {
        "ORQEVIA_SPINE_TOKEN": "synthetic-spine-preflight-credential",
        "ORQEVIA_NOTEBOOK_ADMIN_TOKEN": "synthetic-independent-admin-credential",
        "ORQEVIA_NOTEBOOK_CERT_AGENT_TOKENS_JSON": json.dumps(tokens),
        "ORQEVIA_NOTEBOOK_AGENT_TOKEN_SHA256_JSON": json.dumps(
            {agent: hashlib.sha256(token.encode()).hexdigest() for agent, token in tokens.items()}
        ),
    }


def test_preflight_reports_only_configuration_status():
    env = fixture_config()
    report = credential_preflight(env)
    assert report["status"] == "PASS"
    assert report["valid_bindings"] == report["registered_agents"] == 21
    assert "synthetic-" not in json.dumps(report)
    tokens = json.loads(env["ORQEVIA_NOTEBOOK_CERT_AGENT_TOKENS_JSON"])
    first = next(iter(tokens))
    tokens.pop(first)
    env["ORQEVIA_NOTEBOOK_CERT_AGENT_TOKENS_JSON"] = json.dumps(tokens)
    report = credential_preflight(env)
    assert report["status"] == "FAIL"
    assert report["valid_bindings"] == 20
    assert "synthetic-" not in json.dumps(report)


def test_local_transport_rejects_external_origin_and_redirect(monkeypatch):
    for value in (
        "https://example.invalid:443",
        "http://127.0.0.1:8000/other",
        "http://owner@127.0.0.1:8000",
        "http://localhost",
        "http://127.0.0.1:99999",
    ):
        with pytest.raises(ValueError):
            local_base(value)
    assert local_base("http://127.0.0.1:8000/") == "http://127.0.0.1:8000"
    with pytest.raises(ValueError):
        local_open(urllib.request.Request("https://example.invalid:443/api"), timeout=1)
    assert NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.invalid") is None

    class FakeOpener:
        def open(self, request, *, timeout):
            return request.full_url

    def factory(proxy, redirect):
        assert isinstance(proxy, urllib.request.ProxyHandler)
        assert proxy.proxies == {}
        assert isinstance(redirect, NoRedirect)
        return FakeOpener()

    monkeypatch.setattr(urllib.request, "build_opener", factory)
    assert local_open(urllib.request.Request("http://127.0.0.1:8000/api"), timeout=1).endswith("/api")
