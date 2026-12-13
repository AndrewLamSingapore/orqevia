import copy
import json
import ssl
import urllib.error

import pytest

from app.observability_health import SERVICE_SPECS, operational_health_snapshot
from scripts import collect_operational_health as producer

NOW = 1793077200.0


class FakeRunner:
    def __init__(self, worker=True):
        self.worker = worker
        self.calls = []

    def run(self, args, *, script=None, timeout=3):
        self.calls.append(args)
        if "inspect" in args:
            rows = []
            for service_id, (name, _) in producer.SERVICES.items():
                rows.append(
                    {
                        "container_id": "backend-id" if service_id == "backend" else service_id,
                        "name": "/" + name,
                        "process_state": "running",
                        "started_at": producer.iso(NOW - 600),
                        "source_revision": "a" * 40,
                        "network_mode": "container:backend-id" if service_id == "otel-collector" else "fixture-network",
                        "docker_health": "healthy" if SERVICE_SPECS[service_id][1] else None,
                        "health_observations": [{"observed_at": producer.iso(NOW - 20), "exit_code": 0}]
                        if SERVICE_SPECS[service_id][1]
                        else [],
                    }
                )
            return 0, "\n".join(json.dumps(row) for row in rows)
        if script == producer.BACKEND_READ:
            return 0, json.dumps(
                {
                    "database_read": True,
                    "observed_at": producer.iso(NOW),
                    "worker_started_at": producer.iso(NOW - 20) if self.worker else None,
                    "worker_completed_at": producer.iso(NOW - 15) if self.worker else None,
                    "required_models": ["fixture:1"],
                }
            )
        if script == producer.COACHING_READ:
            return 0, json.dumps({"tick_epoch": NOW - 10, "source_revision": "a" * 40})
        if "logs" in args:
            return 0, producer.iso(NOW - 12) + ' Metrics {"otelcol.signal": "metrics", "data points": 9}'
        if script and ":2000/ready" in script:
            return 0, json.dumps(
                {"ready": True, "status": 200, "ready_connections": 4, "connector_id": "fixture-connector"}
            )
        return 0, "NAME ID SIZE MODIFIED\nfixture:1 abc 1GB now\n"


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setattr(producer.time, "time", lambda: NOW)
    monkeypatch.setenv("ORQEVIA_INTERFACE_HOST_ID", "fixture-host")
    return {
        "native_identity": {"host_id": "fixture-host", "boot_id": producer.iso(NOW - 3600)},
        "host_receipt": {
            "schema": "orqevia.host-metrics.v1",
            "collector_id": "abex-host-metrics-v1",
            "host_id": "fixture-host",
            "boot_id": producer.iso(NOW - 3600),
            "captured_at": NOW - 5,
            "cadence_seconds": 60,
        },
        "integrity": {
            "status": "PASS",
            "observed_at": producer.iso(NOW - 1),
            "reason": "EXPECTED_DIGESTS_AND_ACLS_MATCH",
        },
    }


def https_fixture(path, context, timeout):
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert path in {"/pwa/", "/api/orqevia/intelligence/health"}
    assert 0 < timeout <= 3
    return 200, b'{"ok":true,"observation_count":10}' if path.endswith("/health") else b"ORQEVIA"


def https_url_fixture(url, context, timeout, *, read_body=True):
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert 0 < timeout <= 3
    if url == producer.GATEWAY_HTTPS_URL:
        return 200, {"x-orqevia-health-scope": "GATEWAY_ONLY"}, b"ok"
    if url in producer.TUNNEL_PUBLIC_ROUTES.values():
        raise urllib.error.HTTPError(url, 403, "Forbidden", {"server": "cloudflare", "cf-ray": "fixture-ray"}, None)
    raise AssertionError(url)


def collect(context, tmp_path, *, runner=None, previous=None, canary=None):
    return producer.collect(
        context,
        runner=runner or FakeRunner(),
        budget=producer.Budget(),
        now=NOW,
        previous=previous,
        canary=canary,
        archive_root=tmp_path,
        reader=https_fixture,
        url_reader=https_url_fixture,
        tls_context=ssl.create_default_context(),
        public_tls_context=ssl.create_default_context(),
    )


def test_actual_inventory_and_timestamp_contract(context, tmp_path):
    runner = FakeRunner()
    report = collect(context, tmp_path, runner=runner)
    assert set(producer.SERVICES) == set(SERVICE_SPECS)
    assert all(checks == SERVICE_SPECS[name][2] for name, (_, checks) in producer.SERVICES.items())
    assert len(report["services"]) == 9
    backend = report["services"][0]
    assert backend["health_observed_at"] == producer.iso(NOW - 20)
    assert backend["checks"][1]["observed_at"] == producer.iso(NOW - 15)
    assert report["services"][4]["checks"][0]["observed_at"] == producer.iso(NOW - 10)
    assert report["services"][5]["checks"][0]["observed_at"] == producer.iso(NOW - 12)
    assert all(row["status"] == "PASS" for row in report["collector_checks"])
    assert all("generate" not in arg and "get-secret" not in arg for call in runner.calls for arg in call)
    assert ".Env" not in producer.INSPECT_FORMAT and ".Output" not in producer.INSPECT_FORMAT


def test_process_and_db_read_do_not_invent_worker_or_tunnel_readiness(context, tmp_path):
    report = collect(context, tmp_path, runner=FakeRunner(worker=False))
    backend = report["services"][0]["checks"][1]
    assert backend["status"] == "UNKNOWN"
    assert backend["reason"] == "WORKER_HEARTBEAT_NOT_EXPOSED"
    for service in report["services"][-3:]:
        assert service["process_state"] == "running"
        assert all(row["status"] in {"PASS", "UNKNOWN"} for row in service["checks"])
    gateway = report["services"][-3]["checks"][-1]
    assert gateway["check_id"] == "gateway-https" and gateway["status"] == "PASS"
    tunnel = report["services"][-1]["checks"]
    assert tunnel[0]["check_id"] == "tunnel-connection" and tunnel[0]["status"] == "PASS"
    assert tunnel[1]["check_id"] == "tunnel-https" and tunnel[1]["status"] == "PASS"
    path = tmp_path / "receipt.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    projected = operational_health_snapshot(receipt_path=path, data_dir=tmp_path / "data", now=NOW)
    assert projected["critical_issues"]["critical_count"] is None


def test_gateway_https_probe_validates_health_body_and_scope_header(context):
    def wrong_body(url, tls_context, timeout, *, read_body=True):
        return 200, {"x-orqevia-health-scope": "GATEWAY_ONLY"}, b"nope"

    row = producer.gateway_https_check(
        ssl.create_default_context(), producer.Budget(), reader=wrong_body
    )
    assert row["status"] == "FAIL" and row["reason"] == "GATEWAY_HTTPS_RESPONSE_INVALID"
    assert row["certificate_verified"] is True


def test_tunnel_https_probe_requires_cloudflare_edge_markers(context):
    def non_edge(url, tls_context, timeout, *, read_body=True):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    row = producer.tunnel_https_check(
        "cloudflared-dual",
        producer.TUNNEL_PUBLIC_ROUTES["cloudflared-dual"],
        ssl.create_default_context(),
        producer.Budget(),
        reader=non_edge,
    )
    assert row["status"] == "FAIL" and row["reason"] == "CLOUDFLARE_EDGE_RESPONSE_UNRECOGNIZED"
    assert row["certificate_verified"] is True


def test_gateway_tls_failure_has_no_plaintext_fallback(context):
    def tls_failure(url, tls_context, timeout, *, read_body=True):
        raise urllib.error.URLError(ssl.SSLCertVerificationError("fixture"))

    row = producer.gateway_https_check(
        ssl.create_default_context(), producer.Budget(), reader=tls_failure
    )
    assert row["status"] == "FAIL" and row["certificate_verified"] is False


def test_tunnel_connection_reads_connector_own_ready_endpoint(context, tmp_path):
    class NoReadyRunner(FakeRunner):
        def run(self, args, *, script=None, timeout=3):
            if script and ":2000/ready" in script:
                return 0, json.dumps({"ready": False, "status": 200, "ready_connections": 0})
            return super().run(args, script=script, timeout=timeout)

    report = collect(context, tmp_path, runner=NoReadyRunner())
    rows = report["services"][-1]["checks"]
    assert rows[0]["status"] == "FAIL"
    assert rows[0]["reason"] == "NO_READY_TUNNEL_CONNECTIONS"
    assert rows[0]["ready_connections"] == 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("host_id", "other-host"),
        ("boot_id", "bad-boot"),
        ("captured_at", NOW - 121),
        ("cadence_seconds", 600),
        ("captured_at", float("nan")),
    ],
)
def test_host_identity_and_original_freshness_are_required(context, tmp_path, field, value):
    context["host_receipt"][field] = value
    report = collect(context, tmp_path)
    assert any(row["status"] != "PASS" for row in report["collector_checks"])


def test_otel_current_namespace_is_required():
    metadata = {
        producer.SERVICES["backend"][0]: {"container_id": "new-backend"},
        producer.SERVICES["otel-collector"][0]: {"container_id": "collector-id", "network_mode": "container:old-backend"},
    }
    row = producer.otel_check(metadata, producer.iso(NOW - 1) + ' {"otelcol.signal": "metrics", "data points": 9}', NOW)
    assert row["status"] == "FAIL"
    assert row["reason"] == "OTEL_BACKEND_NETWORK_MISMATCH"


def test_current_independent_collector_network_and_export_are_supported():
    metadata = {
        producer.SERVICES['backend'][0]: {'container_id': 'backend-id', 'network_mode': 'project-net',
                                         'started_at': producer.iso(NOW - 100)},
        producer.SERVICES['otel-collector'][0]: {'container_id': 'collector-id', 'network_mode': 'project-net',
                                                'started_at': producer.iso(NOW - 60)},
    }
    logs = producer.iso(NOW - 1) + ' {"otelcol.signal": "traces", "spans": 3}'
    row = producer.otel_check(metadata, logs, NOW)
    assert row['status'] == 'PASS'
    assert row['reason'] == 'RECENT_EXPORT_ON_CURRENT_BACKEND_NETWORK'
    # Current-looking observations from before this collector start cannot pass.
    metadata[producer.SERVICES['otel-collector'][0]]['started_at'] = producer.iso(NOW)
    assert producer.otel_check(metadata, logs, NOW)['status'] != 'PASS'


def test_intelligence_authentication_boundary_is_not_a_database_read(context):
    def protected(path, tls_context, timeout):
        assert tls_context.verify_mode == ssl.CERT_REQUIRED and tls_context.check_hostname
        raise urllib.error.HTTPError(producer.ORIGIN + path, 401, 'Unauthorized', {}, None)

    row = producer.tls_check('intelligence-https', '/api/orqevia/intelligence/health',
                             ssl.create_default_context(), producer.Budget(), intelligence=True, reader=protected)
    assert row['status'] == 'PASS' and row['certificate_verified'] is True
    assert row['scope'] == 'PROTECTED_HTTPS_AUTH_BOUNDARY_ONLY'
    assert row['http_status'] == 401
    assert row['reason'] == 'HTTPS_AUTH_BOUNDARY_ENFORCED'


def test_auth_boundary_does_not_hide_unhealthy_authenticated_intelligence_service(tmp_path, context):
    report = collect(context, tmp_path)
    service = next(row for row in report['services'] if row['service_id'] == 'intelligence')
    service['docker_health'] = 'unhealthy'
    with_context = tmp_path / 'operational.json'
    with_context.write_text(json.dumps(report))
    observed = operational_health_snapshot(receipt_path=with_context, data_dir=tmp_path / 'state', now=NOW)
    row = next(row for row in observed['service_health']['services'] if row['service_id'] == 'intelligence')
    assert row['status'] == 'CRITICAL'


def test_missing_namespace_metadata_is_unavailable_without_asserting_a_mismatch():
    metadata = {producer.SERVICES["backend"][0]: {"container_id": "current-backend"}}
    row = producer.otel_check(metadata, "", NOW)
    assert row["status"] == "UNKNOWN"
    assert row["reason"] == "OTEL_NAMESPACE_OBSERVATION_UNAVAILABLE"


def test_no_healthcheck_metadata_survives_an_unrelated_malformed_record():
    name = producer.SERVICES["otel-collector"][0]
    raw = "partial invalid JSON\n" + json.dumps(
        {"name": "/" + name, "container_id": "collector-id", "started_at": producer.iso(NOW - 20),
         "network_mode": "container:current-backend", "docker_health": None}
    )
    metadata = producer.inspect_metadata(raw)
    metadata[producer.SERVICES["backend"][0]] = {"container_id": "current-backend", "started_at": producer.iso(NOW - 50)}
    exported = producer.iso(NOW - 1) + ' {"otelcol.signal": "metrics", "data points": 9}'
    row = producer.otel_check(metadata, exported, NOW)
    assert row["status"] == "PASS"
    assert row["observed_at"] == producer.iso(NOW - 1)


@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_container_observations_are_not_last_writer_wins(reverse):
    backend = producer.SERVICES["backend"][0]
    interface = producer.SERVICES["interface"][0]
    ollama = producer.SERVICES["ollama"][0]
    rows = [
        {"name": "/" + backend, "container_id": "a", "process_state": "running"},
        {"name": "/" + backend, "container_id": "b", "process_state": "exited"},
        {"name": "/" + interface, "container_id": "b"},
        {"name": "/" + ollama, "container_id": "c"},
    ]
    if reverse:
        rows.reverse()
    metadata = producer.inspect_metadata("\n".join(json.dumps(row) for row in rows))
    assert set(metadata) == {ollama}


def test_all_docker_probes_use_inspected_ids(context, tmp_path):
    runner = FakeRunner()
    collect(context, tmp_path, runner=runner)
    names = {spec[0] for spec in producer.SERVICES.values()}
    calls = [args for args in runner.calls if "exec" in args or "logs" in args]
    assert calls
    assert all(not names.intersection(args) for args in calls)


def test_invalid_health_observations_do_not_overwrite_identity():
    name = producer.SERVICES["backend"][0]
    raw = json.dumps({"name": "/" + name, "container_id": "a", "health_observations": [None]})
    assert producer.inspect_metadata(raw) == {}


def test_ambiguous_backend_is_not_probed_by_name(context, tmp_path):
    class AmbiguousRunner(FakeRunner):
        def run(self, args, **kwargs):
            code, raw = super().run(args, **kwargs)
            if "inspect" in args:
                raw += "\n" + raw.splitlines()[0]
            return code, raw

    runner = AmbiguousRunner()
    report = collect(context, tmp_path, runner=runner)
    backend = report["services"][0]
    assert backend["process_state"] == "UNKNOWN"
    assert backend["checks"][1]["status"] == "UNKNOWN"
    assert not any("exec" in args and any(target in args for target in ("backend-id", producer.SERVICES["backend"][0])) for args in runner.calls)
    for service in report["services"][-2:]:
        assert service["checks"][0]["status"] == "UNKNOWN"


def test_otel_cannot_pass_without_both_current_start_timestamps():
    metadata = {
        producer.SERVICES['backend'][0]: {'container_id': 'backend-id', 'network_mode': 'project-net'},
        producer.SERVICES['otel-collector'][0]: {'container_id': 'collector-id', 'network_mode': 'project-net'},
    }
    logs = producer.iso(NOW - 1) + ' {"otelcol.signal": "traces", "spans": 3}'
    row = producer.otel_check(metadata, logs, NOW)
    assert row['status'] == 'UNKNOWN'
    assert row['reason'] == 'OTEL_CONTAINER_START_OBSERVATION_UNAVAILABLE'


def test_https_verification_failure_has_no_plaintext_fallback(context):
    calls = []

    def failed(path, tls_context, timeout):
        calls.append(path)
        raise urllib.error.URLError(ssl.SSLCertVerificationError("fixture"))

    row = producer.tls_check("interface-https", "/pwa/", ssl.create_default_context(), producer.Budget(), reader=failed)
    assert calls == ["/pwa/"]
    assert row["status"] == "FAIL" and row["certificate_verified"] is False
    assert row["source"] == "https://localhost:8443/pwa/"


@pytest.mark.parametrize("raw", [
    b'{"status":"FAIL","status":"PASS"}',
    b'{"nested":{"status":"FAIL","status":"PASS"}}',
    b'[]',
])
def test_observation_file_rejects_ambiguous_or_nonobject_json(tmp_path, raw):
    path = tmp_path / "receipt.json"
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        producer.load_json(path)


def test_observation_file_bounds_bytes_even_if_stat_underreports(tmp_path, monkeypatch):
    path = tmp_path / "receipt.json"
    path.write_bytes(b'{"value":"too long"}')
    original = type(path).stat

    def fake_stat(self, *args, **kwargs):
        if self == path and kwargs.get("follow_symlinks", True):
            class Size:
                st_size = 1
            return Size()
        return original(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "stat", fake_stat)
    with pytest.raises(ValueError):
        producer.load_json(path, maximum=8)


def test_observation_file_accepts_exact_limit_and_bom(tmp_path):
    path = tmp_path / "receipt.json"
    raw = b"\xef\xbb\xbf" + b'{"ok":true}'
    path.write_bytes(raw)
    assert producer.load_json(path, maximum=len(raw)) == {"ok": True}


def test_malformed_archive_does_not_suppress_other_history(tmp_path):
    good = {"schema_version": "orqevia.full-stack-canary.v1",
            "checks": [{"name": "fixture", "status": "PASS", "observed_at": producer.iso(NOW - 1)}]}
    (tmp_path / "FULL-STACK-CANARY-01.json").write_text('{"x":1,"x":2}')
    (tmp_path / "FULL-STACK-CANARY-02.json").write_text(json.dumps(good))
    invalid = {"schema_version": "orqevia.full-stack-canary.v1", "checks": None}
    assert producer.history_for(invalid, {}, tmp_path)["fixture"]["last_success_at"] == producer.iso(NOW - 1)


def test_history_retains_all_48_small_archives_within_byte_budget(tmp_path):
    for i in range(49):
        record = {"schema_version": "orqevia.full-stack-canary.v1",
                  "checks": [{"name": f"fixture-{i}", "status": "PASS",
                              "observed_at": producer.iso(NOW - 49 + i)}]}
        (tmp_path / f"FULL-STACK-CANARY-{i:02}.json").write_text(json.dumps(record))
    result = producer.history_for({}, {}, tmp_path)
    assert set(result) == {f"fixture-{i}" for i in range(1, 49)}


def test_history_prioritizes_newest_archives_when_byte_budget_is_exhausted(tmp_path):
    for i in range(20):
        record = {"schema_version": "orqevia.full-stack-canary.v1", "padding": "x" * 120000,
                  "checks": [{"name": f"fixture-{i}", "status": "PASS",
                              "observed_at": producer.iso(NOW - 20 + i)}]}
        (tmp_path / f"FULL-STACK-CANARY-{i:02}.json").write_text(json.dumps(record))
    result = producer.history_for({}, {}, tmp_path)
    assert set(result) == {f"fixture-{i}" for i in range(4, 20)}


def test_duplicate_historical_check_names_do_not_change_prior_evidence(tmp_path):
    prior = {"canary_check_history": {"fixture": {"first_failure_at": producer.iso(NOW - 10)}}}
    record = {"schema_version": "orqevia.full-stack-canary.v1", "checks": [
        {"name": "fixture", "status": "PASS", "observed_at": producer.iso(NOW - 1)},
        {"name": "fixture", "status": "FAIL", "observed_at": producer.iso(NOW - 2)},
        {"name": "other", "status": "PASS", "observed_at": producer.iso(NOW - 1)},
    ]}
    result = producer.history_for(record, prior, tmp_path)
    assert result["fixture"] == prior["canary_check_history"]["fixture"]
    assert result["other"]["last_success_at"] == producer.iso(NOW - 1)


def test_original_canary_and_history_are_not_redated(context, tmp_path):
    passed = {
        "schema_version": "orqevia.full-stack-canary.v1",
        "checks": [{"name": "deployment-identity", "status": "PASS", "observed_at": producer.iso(NOW - 1200)}],
    }
    failed = {
        "schema_version": "orqevia.full-stack-canary.v1",
        "observed_at_utc": producer.iso(NOW - 600),
        "checks": [{"name": "deployment-identity", "status": "FAIL", "observed_at": producer.iso(NOW - 610)}],
    }
    (tmp_path / "FULL-STACK-CANARY-01.json").write_text(json.dumps(passed), encoding="utf-8")
    (tmp_path / "FULL-STACK-CANARY-02.json").write_text(json.dumps(failed), encoding="utf-8")
    original = copy.deepcopy(failed)
    report = collect(context, tmp_path, canary=failed)
    assert report["canary"] == original
    assert report["canary_check_history"]["deployment-identity"] == {
        "last_success_at": producer.iso(NOW - 1200),
        "first_failure_at": producer.iso(NOW - 610),
    }


def test_unknown_interval_preserves_first_failure_until_real_recovery():
    previous = {
        "services": [
            {
                "service_id": "interface",
                "checks": [
                    {
                        "check_id": "interface-https",
                        "status": "UNKNOWN",
                        "last_success_at": producer.iso(NOW - 200),
                        "first_failure_at": producer.iso(NOW - 100),
                    }
                ],
            }
        ]
    }
    report = {
        "services": [
            {
                "service_id": "interface",
                "checks": [
                    producer.check(
                        "interface-https", "HTTPS_READINESS", "FAIL", producer.iso(NOW), "FIXTURE", "fixture", "FIXTURE"
                    )
                ],
            }
        ]
    }
    producer.merge_check_history(report, previous)
    assert report["services"][0]["checks"][0]["first_failure_at"] == producer.iso(NOW - 100)


def test_atomic_publication_replaces_complete_json_and_leaves_no_tempfile(tmp_path):
    path = tmp_path / "operational-health.json"
    producer.atomic_write(path, {"old": True})
    producer.atomic_write(path, {"new": True})
    assert json.loads(path.read_bytes()) == {"new": True}
    assert list(tmp_path.iterdir()) == [path]


def test_budget_does_not_start_another_operation_after_expiry(monkeypatch):
    monkeypatch.setattr(producer.time, "monotonic", lambda: 100)
    budget = producer.Budget(seconds=1)
    monkeypatch.setattr(producer.time, "monotonic", lambda: 102)
    with pytest.raises(TimeoutError):
        budget.remaining(3)
