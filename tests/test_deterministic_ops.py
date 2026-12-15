import hashlib
import pytest
from app.deterministic_ops import DeterministicOps


def test_content_and_source_version_invalidate(tmp_path):
    ops = DeterministicOps(source_version='a', max_entries=2)
    p = tmp_path/'evidence.json'
    p.write_bytes(b'{"a":1}')
    before = ops.retrieve_file(tmp_path, p.name)[1]
    assert ops.retrieve_file(tmp_path, p.name)[1] == before
    assert ops.metrics['hits'] == 1
    p.write_bytes(b'{"a":2}')
    assert ops.retrieve_file(tmp_path, p.name)[1] != before
    with pytest.raises(ValueError):
        ops.retrieve_file(tmp_path, p.name, expected_sha256=before)
    misses = ops.metrics['misses']
    ops.source_version = 'b'
    ops.retrieve_file(tmp_path, p.name)
    assert ops.metrics['misses'] == misses + 1
    assert ops.metrics['model_calls'] == 0


def test_exact_ops_and_schema():
    ops = DeterministicOps(source_version='fixture')
    assert ops.execute('sha256', b'abc') == hashlib.sha256(b'abc').hexdigest()
    assert ops.execute('json_format', b'{"b":2,"a":1}') == '{\n  "a": 1,\n  "b": 2\n}'
    assert ops.validate_schema({'a': 2}, {'a': 'integer'})
    assert not ops.validate_schema({'a': True}, {'a': 'integer'})
    assert not ops.validate_schema({'a': 2, 'extra': 3}, {'a': 'integer'})
    with pytest.raises(ValueError): ops.execute('json_validate', b'{"a": NaN}')
    with pytest.raises(ValueError): ops.execute('json_validate', b'{"a":1,"a":2}')
    with pytest.raises(ValueError): ops.execute('shell', b'anything')


@pytest.mark.parametrize('path', ['../outside', '..\\outside', 'C:\\Windows\\x', '\\\\host\\share\\x', 'x:stream', '/etc/passwd'])
def test_path_escapes(tmp_path, path):
    with pytest.raises(ValueError): DeterministicOps(source_version='a').retrieve_file(tmp_path, path)


def test_artifact_tamper_is_not_cached(tmp_path):
    from app.artifact_factory import ArtifactFactory
    factory = ArtifactFactory(tmp_path)
    receipt = factory.create(kind='json', content='{}', task_id='t', creator='fixture', provenance='test')
    ops = DeterministicOps(source_version='a')
    assert ops.retrieve_artifact(factory, receipt['artifact_id'])[1] == b'{}'
    (tmp_path/receipt['artifact_id']/receipt['location']).write_bytes(b'changed')
    with pytest.raises(ValueError): ops.retrieve_artifact(factory, receipt['artifact_id'])


@pytest.mark.parametrize('operation', ['json_validate', 'json_format'])
@pytest.mark.parametrize('content', [b'{"n":1e999}', b'{"n":[-1e999]}'])
def test_exact_json_rejects_overflow(operation, content):
    ops = DeterministicOps(source_version='fixture')
    with pytest.raises(ValueError, match='Non-finite JSON number'):
        ops.execute(operation, content)


def test_sha256_uses_single_digest(monkeypatch):
    original = hashlib.sha256
    calls = []
    def counted(content):
        calls.append(content)
        return original(content)
    monkeypatch.setattr(hashlib, 'sha256', counted)
    ops = DeterministicOps(source_version='fixture')
    assert ops.execute('sha256', b'abc') == original(b'abc').hexdigest()
    assert calls == [b'abc']


def test_large_format_results_do_not_displace_small_cache_entries():
    import json
    import sys
    ops = DeterministicOps(source_version='fixture', max_entries=2)
    small = b'{"a":1}'
    large = json.dumps({'value': 'x' * 10000}).encode()
    expected = json.dumps(json.loads(large), sort_keys=True, indent=2, ensure_ascii=False)
    ops.execute('json_format', small)
    for _ in range(3):
        assert ops.execute('json_format', large) == expected
    assert len(ops._cache) == 1
    assert sum(sys.getsizeof(v) for v in ops._cache.values()) <= ops.MAX_CACHED_RESULT_BYTES
    assert ops.execute('json_format', small) == '{\n  "a": 1\n}'
    assert ops.metrics['hits'] == 1
    assert ops.metrics['misses'] == 4
    assert ops.metrics['model_calls'] == 0


@pytest.mark.parametrize("budget", [True, 4095, 524289, 4096.0, "4096"])
def test_opt_in_result_budget_rejects_invalid_values(budget):
    with pytest.raises(ValueError, match="Bounded result budget required"):
        DeterministicOps(source_version="fixture", result_budget_bytes=budget)


def test_opt_in_result_budget_reuses_large_outputs_and_bounds_eviction():
    import json
    import sys

    ops = DeterministicOps(source_version="fixture", result_budget_bytes=524288)
    raw = json.dumps({"value": "x" * 65536}).encode()
    expected = json.dumps(json.loads(raw), sort_keys=True, indent=2, ensure_ascii=False)
    assert ops.execute("json_format", raw) == expected
    assert ops.execute("json_format", raw) == expected
    assert ops.metrics["hits"] == 1
    for i in range(32):
        ops.execute("json_format", json.dumps({"i": i, "value": "x" * 65536}).encode())
        assert sum(sys.getsizeof(v) for v in ops._cache.values()) == ops._retained_result_bytes <= 524288
        assert len(ops._cache) <= ops.max_entries
    assert ops.metrics["model_calls"] == 0


def test_opt_in_result_budget_preserves_oversize_output_without_retention():
    import json

    ops = DeterministicOps(source_version="fixture", result_budget_bytes=524288)
    raw = json.dumps({"value": "x" * 200000}).encode()
    expected = json.dumps(json.loads(raw), sort_keys=True, indent=2, ensure_ascii=False)
    assert ops.execute("json_format", raw) == expected
    assert not ops._cache
    assert ops._retained_result_bytes == 0
    with pytest.raises(ValueError):
        ops.execute("json_format", b'{"n":1e999}')
