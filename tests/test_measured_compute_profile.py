import hashlib,io,json,urllib.request
from types import SimpleNamespace
import pytest
from app import compute_profile as cp
from app.settings import SETTINGS


def mock_runtime_opener(monkeypatch, responder):
    def open_response(request, timeout):
        response = responder(request.full_url, timeout)
        response.status = 200
        return response
    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: SimpleNamespace(open=open_response))


@pytest.fixture
def measured(tmp_path,monkeypatch):
    raw=json.dumps({'schema':'abex.measured-compute.v1','normal_concurrency':1,
                    'minimum_available_mib':8192,'context_tokens':8192,'output_limit':512,
                    'runtime_version':'fixture-ollama',
                    'models':{'gemma3:1b':{'digest':'a'*64}}}).encode()
    path=tmp_path/'profile.json';path.write_bytes(raw)
    monkeypatch.setenv('ORQEVIA_MEASURED_COMPUTE_PROFILE',str(path))
    monkeypatch.setenv('ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256',hashlib.sha256(raw).hexdigest())
    cp.load_compute_profile.cache_clear()
    cp.runtime_compute_profile.cache_clear()
    def urlopen(url, timeout):
        assert timeout == 10
        if url.endswith('/api/version'):
            return io.BytesIO(b'{"version":"fixture-ollama"}')
        assert url.endswith('/api/tags')
        return io.BytesIO(json.dumps({'models':[{'name':'gemma3:1b','digest':'a'*64}]}).encode())
    mock_runtime_opener(monkeypatch, urlopen)
    yield path
    cp.load_compute_profile.cache_clear()
    cp.runtime_compute_profile.cache_clear()


def test_changed_profile_fails_closed(measured):
    measured.write_text('{}')
    with pytest.raises(RuntimeError,match='integrity'):cp.load_compute_profile()


def test_malformed_requested_profile_degrades_without_admission_gate(measured):
    measured.write_text('{}')
    assert cp.runtime_compute_profile() is None
    settings=SimpleNamespace(multi_specialist_workers=1,context_tokens=8192,
                             max_output_tokens=512,required_models=['gemma3:1b'])
    cp.validate_configuration(settings,SimpleNamespace(global_concurrency=1))
    assert cp.generation_options()=={}
    cp.require_compute_capacity('gemma3:1b')


def test_missing_optional_profile_keeps_runtime_available_at_baseline(measured):
    measured.unlink()
    assert cp.runtime_compute_profile() is None


@pytest.mark.parametrize('missing', ['context_tokens','output_limit','models'])
def test_hash_pinned_incomplete_requested_profile_fails_closed(measured,monkeypatch,missing):
    profile=json.loads(measured.read_text())
    del profile[missing]
    raw=json.dumps(profile).encode()
    measured.write_bytes(raw)
    monkeypatch.setenv('ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256',hashlib.sha256(raw).hexdigest())
    cp.load_compute_profile.cache_clear()
    cp.runtime_compute_profile.cache_clear()
    assert cp.runtime_compute_profile() is None
    settings=SimpleNamespace(multi_specialist_workers=1,context_tokens=8192,
                             max_output_tokens=512,required_models=['gemma3:1b'])
    cp.validate_configuration(settings,SimpleNamespace(global_concurrency=1))


def test_profile_cannot_expand_scheduler_or_models(measured):
    settings=SimpleNamespace(ollama_base_url='http://fixture',multi_specialist_workers=1,
                             context_tokens=8192,max_output_tokens=512,required_models=['gemma3:1b'])
    cp.validate_configuration(settings,SimpleNamespace(global_concurrency=1))
    with pytest.raises(RuntimeError,match='concurrency'):cp.validate_configuration(settings,SimpleNamespace(global_concurrency=2))
    with pytest.raises(PermissionError,match='Model'):cp.require_compute_capacity('unmeasured-model')


@pytest.mark.parametrize('mutation', [
    {'runtime_version': None},
    {'runtime_version': ''},
    {'models': {'gemma3:1b': {}}},
    {'models': {'gemma3:1b': {'digest': 'not-a-digest'}}},
])
def test_measured_profile_requires_pinned_runtime_and_model_bytes(measured, monkeypatch, mutation):
    profile = json.loads(measured.read_text())
    profile.update(mutation)
    raw = json.dumps(profile).encode()
    measured.write_bytes(raw)
    monkeypatch.setenv('ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256', hashlib.sha256(raw).hexdigest())
    cp.load_compute_profile.cache_clear()
    cp.runtime_compute_profile.cache_clear()
    with pytest.raises(RuntimeError, match='runtime identity'):
        cp.load_compute_profile()
    assert cp.runtime_compute_profile() is None


def test_live_runtime_and_digest_mismatch_block_measured_start(measured, monkeypatch):
    settings=SimpleNamespace(ollama_base_url='http://fixture',multi_specialist_workers=1,
                             context_tokens=8192,max_output_tokens=512,
                             required_models=['gemma3:1b'])
    policy=SimpleNamespace(global_concurrency=1)
    cp.validate_configuration(settings,policy)
    def wrong_version(url, timeout):
        return io.BytesIO(b'{"version":"wrong"}' if url.endswith('/api/version') else
                          json.dumps({'models':[{'name':'gemma3:1b','digest':'a'*64}]}).encode())
    mock_runtime_opener(monkeypatch, wrong_version)
    with pytest.raises(RuntimeError, match='runtime differs'):
        cp.validate_configuration(settings,policy)
    def wrong_digest(url, timeout):
        return io.BytesIO(b'{"version":"fixture-ollama"}' if url.endswith('/api/version') else
                          json.dumps({'models':[{'name':'gemma3:1b','digest':'b'*64}]}).encode())
    mock_runtime_opener(monkeypatch, wrong_digest)
    with pytest.raises(RuntimeError, match='digest differs'):
        cp.validate_configuration(settings,policy)


def test_claim_probe_timeout_is_bounded_and_fails_closed(measured, monkeypatch):
    observed = []
    def stalled(_url, timeout):
        observed.append(timeout)
        raise TimeoutError('fixture backend stalled')
    mock_runtime_opener(monkeypatch, stalled)
    with pytest.raises(RuntimeError, match='identity unavailable'):
        cp.verify_runtime_identity(cp.load_compute_profile(), 'http://fixture', timeout=1)
    assert observed == [1]


def test_low_memory_holds_inference_without_authority_change(measured,monkeypatch):
    import psutil
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=8192*1048576-1))
    with pytest.raises(PermissionError,match='reserve'):cp.require_compute_capacity('gemma3:1b')
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=8192*1048576))
    cp.require_compute_capacity('gemma3:1b')


def test_bounded_work_respects_memory_reserve_without_model_requirement(measured,monkeypatch):
    import psutil
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=8192*1048576))
    cp.require_bounded_work_capacity()
    with pytest.raises(PermissionError,match='Model'):
        cp.require_compute_capacity('unmeasured-model')
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=8192*1048576-1))
    with pytest.raises(PermissionError,match='reserve'):
        cp.require_bounded_work_capacity()


def test_owned_guardian_reservation_preserves_model_eligibility_without_double_reserving_ram(measured,monkeypatch):
    import psutil
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=1))
    with pytest.raises(PermissionError,match='reserve'):
        cp.require_compute_capacity('gemma3:1b')
    cp.require_compute_capacity('gemma3:1b',already_admitted=True)
    with pytest.raises(PermissionError,match='Model'):
        cp.require_compute_capacity('unmeasured-model',already_admitted=True)


@pytest.mark.parametrize("context,output", [(8193, 512), (8192, 513), (True, 512), (8192, 0)])
def test_request_envelope_cannot_exceed_measured_bounds(measured, context, output):
    with pytest.raises(PermissionError, match="token envelope"):
        cp.require_compute_capacity(
            "gemma3:1b", already_admitted=True, context_tokens=context, output_tokens=output
        )


@pytest.mark.parametrize("models", [
    [{"name": "gemma3:1b", "digest": "b" * 64}, {"name": "gemma3:1b", "digest": "a" * 64}],
    [{"name": "gemma3:1b", "digest": "a" * 64}, {"name": "other", "digest": None}],
    {"gemma3:1b": "a" * 64},
])
def test_ambiguous_runtime_inventory_rejected_at_admission(measured, monkeypatch, models):
    import psutil
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=8192*1048576))
    calls = []

    def response(url, timeout):
        calls.append((url, timeout))
        return io.BytesIO(json.dumps(
            {"version": "fixture-ollama"} if url.endswith("/api/version") else {"models": models}
        ).encode())

    mock_runtime_opener(monkeypatch, response)
    with pytest.raises(RuntimeError, match="identity unavailable"):
        cp.require_compute_capacity("gemma3:1b", "http://fixture", context_tokens=8192, output_tokens=512)
    assert calls == [("http://fixture/api/version", 1), ("http://fixture/api/tags", 1)]


def test_measured_request_revalidates_explicit_endpoint(measured, monkeypatch):
    import psutil
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=8192*1048576))
    version = ["fixture-ollama"]

    def response(url, timeout):
        assert timeout == 1
        return io.BytesIO(json.dumps(
            {"version": version[0]} if url.endswith("/api/version")
            else {"models": [{"name": "gemma3:1b", "digest": "a" * 64}]}
        ).encode())

    mock_runtime_opener(monkeypatch, response)
    cp.require_compute_capacity("gemma3:1b", "http://fixture", context_tokens=8192, output_tokens=512)
    version[0] = "drifted"
    with pytest.raises(RuntimeError, match="runtime differs"):
        cp.require_compute_capacity("gemma3:1b", "http://fixture", context_tokens=8192, output_tokens=512)


@pytest.mark.parametrize("raw", [
    b'{"version":"fixture-ollama","version":"fixture-ollama"}',
    b'{"version":"fixture-ollama","extra":NaN}',
    b' ' * (cp.MAX_IDENTITY_RESPONSE_BYTES + 1),
])
def test_measured_runtime_wire_rejects_invalid_or_oversized_response(measured, monkeypatch, raw):
    mock_runtime_opener(monkeypatch, lambda url, timeout: io.BytesIO(raw))
    with pytest.raises(RuntimeError, match="identity unavailable"):
        cp.verify_runtime_identity(cp.load_compute_profile(), "http://fixture", timeout=1)


@pytest.mark.parametrize("payload", [
    b'{"version":"fixture-ollama","version":"fixture-ollama"}',
    b'{"version":"fixture-ollama"}' + b' ' * cp.MAX_IDENTITY_RESPONSE_BYTES,
    b'[]',
])
def test_invalid_version_response_is_bounded_and_never_requests_inventory(measured, monkeypatch, payload):
    calls = []

    def response(url, timeout):
        calls.append((url, timeout))
        return io.BytesIO(payload)

    mock_runtime_opener(monkeypatch, response)
    with pytest.raises(RuntimeError, match="identity unavailable"):
        cp.verify_runtime_identity(cp.load_compute_profile(), "http://fixture", timeout=1)
    assert calls == [("http://fixture/api/version", 1)]


def test_mismatched_version_never_requests_model_inventory(measured, monkeypatch):
    calls = []

    def response(url, timeout):
        calls.append(url)
        return io.BytesIO(b'{"version":"wrong"}')

    mock_runtime_opener(monkeypatch, response)
    with pytest.raises(RuntimeError, match="runtime differs"):
        cp.verify_runtime_identity(cp.load_compute_profile(), "http://fixture", timeout=1)
    assert calls == ["http://fixture/api/version"]


def test_identity_inventory_rejects_valid_prefix_with_oversized_suffix(measured, monkeypatch):
    version = b'{"version":"fixture-ollama"}'
    models = json.dumps({"models": [{"name": "gemma3:1b", "digest": "a" * 64}]}).encode()
    payload = models.ljust(cp.MAX_IDENTITY_RESPONSE_BYTES, b' ') + b'x'
    mock_runtime_opener(monkeypatch,
                        lambda url, timeout: io.BytesIO(version if url.endswith("/api/version") else payload))
    with pytest.raises(RuntimeError, match="identity unavailable"):
        cp.verify_runtime_identity(cp.load_compute_profile(), "http://fixture", timeout=1)


@pytest.mark.parametrize("case,expected_error,expected_routes", [
    ("match", None, ["/api/version", "/api/tags"]),
    ("version_drift", "runtime differs", ["/api/version"]),
    ("digest_drift", "digest differs", ["/api/version", "/api/tags"]),
    ("missing_model", "digest differs", ["/api/version", "/api/tags"]),
    ("malformed", "identity unavailable", ["/api/version", "/api/tags"]),
    ("unavailable", "identity unavailable", ["/api/version"]),
])
def test_owned_reservation_revalidates_reported_runtime_without_second_ram_check(
    measured, monkeypatch, case, expected_error, expected_routes
):
    calls = []

    def no_second_ram_check():
        pytest.fail("An existing reservation must not recheck free RAM")

    monkeypatch.setattr(cp, "require_bounded_work_capacity", no_second_ram_check)

    def response(url, timeout):
        assert timeout == 1
        route = url.removeprefix("http://fixture")
        calls.append(route)
        if case == "unavailable":
            raise TimeoutError("fixture")
        if route == "/api/version":
            version = "wrong" if case == "version_drift" else "fixture-ollama"
            return io.BytesIO(json.dumps({"version": version}).encode())
        assert route == "/api/tags"
        if case == "malformed":
            return io.BytesIO(b'{"models": null}')
        models = [] if case == "missing_model" else [
            {"name": "gemma3:1b", "digest": ("b" if case == "digest_drift" else "a") * 64}
        ]
        return io.BytesIO(json.dumps({"models": models}).encode())

    mock_runtime_opener(monkeypatch, response)

    def admit():
        cp.require_compute_capacity(
            "gemma3:1b", "http://fixture", already_admitted=True,
            context_tokens=8192, output_tokens=512,
        )

    if expected_error:
        with pytest.raises(RuntimeError, match=expected_error):
            admit()
    else:
        admit()
    assert calls == expected_routes
